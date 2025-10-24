import asyncio
import json
import random
import subprocess
import sys
from game import creer_jeu_de_cartes

PORT = 8000
MAX_JOUEURS = 4

clients = []  # [(reader, writer)]
joueurs = {}  # {"joueur_1": {"main": {...}, "queue": asyncio.Queue()}}
piles = []
scores = {}
deck_values = {}
available_cards = []

# -------------------------------
# Fonctions utilitaires
# -------------------------------

async def envoyer(writer, message):
    try:
        writer.write((json.dumps(message) + "\n").encode())
        await writer.drain()
    except ConnectionResetError:
        pass


async def recevoir(reader):
    try:
        data = await reader.readline()
        if not data:
            return None
        return json.loads(data.decode())
    except Exception:
        return None


def distribution_initiale(nb_joueurs: int):
    global joueurs, piles, scores, available_cards, deck_values
    deck_values = creer_jeu_de_cartes()
    available_cards = list(deck_values.keys())
    random.shuffle(available_cards)

    joueurs = {
        f"joueur_{i+1}": {"main": {}, "queue": asyncio.Queue()}
        for i in range(nb_joueurs)
    }
    scores = {f"joueur_{i+1}": 0 for i in range(nb_joueurs)}

    for joueur in joueurs.keys():
        for _ in range(10):
            c = available_cards.pop()
            joueurs[joueur]["main"][c] = deck_values[c]

    piles = []
    for _ in range(4):
        c = available_cards.pop()
        piles.append([c])


# -------------------------------
# Gestion d’un joueur
# -------------------------------

async def player_listener(nom, reader, writer):
    """Boucle dédiée à un joueur. Elle lit ses messages sans bloquer les autres."""
    queue = joueurs[nom]["queue"]

    while True:
        data = await recevoir(reader)
        if data is None:
            print(f"{nom} déconnecté.")
            await queue.put({"type": "disconnect"})
            return

        typ = data.get("type")

        if typ == "play":
            carte = data.get("carte")
            if carte not in joueurs[nom]["main"]:
                await envoyer(writer, {"type": "invalid", "message": "Carte invalide"})
                continue
            await queue.put({"type": "play", "carte": carte})

        elif typ == "choose_pile":
            idx = data.get("index")
            await queue.put({"type": "choose_pile", "index": idx})


# -------------------------------
# Boucle principale du jeu
# -------------------------------

async def boucle_de_jeu():
    """Boucle principale du jeu : totalement non bloquante"""
    global piles, scores, joueurs

    while True:
        # notifier tous les joueurs qu’ils peuvent jouer
        for i, (_, writer) in enumerate(clients):
            await envoyer(writer, {"type": "tour", "message": "Choisissez une carte à jouer"})

        # attendre que tous jouent
        cartes_jouees = {}
        disconnect = False

        while len(cartes_jouees) < len(joueurs):
            for nom, info in joueurs.items():
                if nom in cartes_jouees:
                    continue
                try:
                    data = info["queue"].get_nowait()
                except asyncio.QueueEmpty:
                    continue

                if data["type"] == "disconnect":
                    disconnect = True
                    break

                if data["type"] == "play":
                    cartes_jouees[nom] = data["carte"]
                    joueurs[nom]["main"].pop(data["carte"], None)

            if disconnect:
                break
            await asyncio.sleep(0.05)

        if disconnect:
            print("Un joueur s'est déconnecté.")
            for _, w in clients:
                await envoyer(w, {"type": "end", "message": "Un joueur s'est déconnecté"})
            return

        # trier les cartes
        ordre = sorted(cartes_jouees.items(), key=lambda x: x[1])
        events = []

        for nom, carte in ordre:
            piles_possibles = [i for i, p in enumerate(piles) if p[-1] < carte]
            if piles_possibles:
                idx = min(piles_possibles, key=lambda i: carte - piles[i][-1])
                piles[idx].append(carte)
                events.append({"type": "add", "pile": idx, "carte": carte, "joueur": nom})

                if len(piles[idx]) > 5:
                    removed = piles[idx][:-1]
                    points = sum(deck_values[c] for c in removed)
                    scores[nom] += points
                    events.append({
                        "type": "explode",
                        "pile": idx,
                        "removed": removed,
                        "points": points,
                        "joueur": nom
                    })
                    piles[idx] = [piles[idx][-1]]
            else:
                # aucun pile inférieure — on demande
                idx_joueur = int(nom.split("_")[1]) - 1
                reader, writer = clients[idx_joueur]
                await envoyer(writer, {"type": "choose_pile", "piles": piles})
                choix = None
                while choix is None:
                    data = await joueurs[nom]["queue"].get()
                    if data["type"] == "disconnect":
                        disconnect = True
                        break
                    if data["type"] == "choose_pile":
                        idx = data["index"]
                        if 0 <= idx < len(piles):
                            choix = idx
                        else:
                            await envoyer(writer, {"type": "invalid", "message": "Index de pile invalide"})
                if disconnect:
                    break

                removed = piles[choix]
                points = sum(deck_values[c] for c in removed)
                scores[nom] += points
                piles[choix] = [carte]
                events.append({
                    "type": "clear_and_add",
                    "pile": choix,
                    "removed": removed,
                    "points": points,
                    "carte": carte,
                    "joueur": nom
                })

        # envoyer mise à jour
        for i, (_, writer) in enumerate(clients):
            nom = f"joueur_{i+1}"
            await envoyer(writer, {
                "type": "update",
                "piles": piles,
                "main": list(joueurs[nom]["main"].keys()),
                "scores": scores,
                "events": events
            })

        # fin de partie
        if all(len(j["main"]) == 0 for j in joueurs.values()):
            for _, w in clients:
                await envoyer(w, {"type": "end", "message": "Partie terminée", "scores": scores})
            print("Partie terminée.")
            return


# -------------------------------
# Gestion du serveur
# -------------------------------

async def gerer_client(reader, writer):
    addr = writer.get_extra_info('peername')
    print(f"Connexion: {addr}")
    clients.append((reader, writer))

    if len(clients) == MAX_JOUEURS:
        print("Nombre de joueurs atteint — démarrage.")
        distribution_initiale(MAX_JOUEURS)

        # notifier et démarrer listeners
        for i, (r, w) in enumerate(clients):
            nom = f"joueur_{i+1}"
            await envoyer(w, {"type": "start", "nom": nom, "main": list(joueurs[nom]["main"].keys()), "piles": piles, "scores": scores})
            asyncio.create_task(player_listener(nom, r, w))

        await boucle_de_jeu()
    else:
        await envoyer(writer, {"type": "wait", "message": "En attente d'autres joueurs..."})


async def main():
    try:
        server = await asyncio.start_server(gerer_client, "0.0.0.0", PORT)
    except OSError:
        try:
            pid = subprocess.check_output(["lsof", "-t", f"-i:{PORT}"]).decode().strip()
            print(f"Port {PORT} occupé, kill PID {pid}")
            subprocess.run(["kill", "-9"] + pid.split())
            server = await asyncio.start_server(gerer_client, "0.0.0.0", PORT)
        except Exception as e:
            print("Impossible de libérer le port:", e)
            sys.exit(1)

    print(f"Serveur lancé sur le port {PORT}")
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
