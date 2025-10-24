import random

def creer_jeu_de_cartes():
    jeu = {}
    for i in range(1, 105):
        if i % 40 == 0:
            jeu[i] = 10
        elif i % 25 == 0:
            jeu[i] = 5
        elif i % 15 == 0:
            jeu[i] = 3
        elif i % 5 == 0:
            jeu[i] = 2
        else:
            jeu[i] = 1
    return jeu


def creation_mains(nb_joueurs, jeu_de_carte):
    joueurs = {f"joueur_{i+1}": {} for i in range(nb_joueurs)}
    cartes = list(jeu_de_carte.keys())
    random.shuffle(cartes)
    for i, joueur in enumerate(joueurs):
        for _ in range(10):
            carte = cartes.pop()
            joueurs[joueur][carte] = jeu_de_carte[carte]
    return joueurs, cartes


def initialiser_piles(jeu_de_carte):
    cartes = list(jeu_de_carte.keys())
    random.shuffle(cartes)
    piles = [[cartes.pop()] for _ in range(4)]
    for pile in piles:
        del jeu_de_carte[pile[0]]
    return piles


import random

def jouer_tour(joueurs, piles, cartes_choisies):
    """
    Applique un tour de jeu :
    - cartes_choisies : dict {joueur: carte}
    - joueurs : dict {joueur: {carte: valeur}}
    - piles : liste de listes [[carte1, carte2, ...], ...]
    """

    # Trier les cartes dans l'ordre croissant (règle du 6 qui prend)
    cartes_tries = sorted(cartes_choisies.items(), key=lambda x: x[1])

    for joueur, carte in cartes_tries:
        # Retirer la carte de la main du joueur
        if carte in joueurs[joueur]:
            joueurs[joueur].pop(carte)

        # Trouver les piles dont la dernière carte est inférieure
        piles_possibles = [pile for pile in piles if pile[-1] < carte]

        if piles_possibles:
            # On place sur la pile dont la dernière carte est la plus proche inférieure
            pile_cible = min(piles_possibles, key=lambda p: carte - p[-1])
            pile_cible.append(carte)

            # Si la pile dépasse 5 cartes, elle "explose" et devient une nouvelle pile
            if len(pile_cible) > 5:
                print(f"{joueur} fait exploser une pile : {pile_cible}")
                pile_cible.clear()
                pile_cible.append(carte)

        else:
            # Si aucune pile inférieure : le joueur doit ramasser une pile
            pile_a_ramasser = random.choice(piles)
            print(f"{joueur} doit ramasser la pile {pile_a_ramasser}")
            pile_a_ramasser.clear()
            pile_a_ramasser.append(carte)

    return piles