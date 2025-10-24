# client.py
import asyncio
import json
import tkinter as tk
from tkinter import messagebox, simpledialog
from threading import Thread

SERVER_IP = "192.168.28.104"
PORT = 8000

class NetworkClient:
    def __init__(self, ui_callback):
        self.reader = None
        self.writer = None
        self.loop = asyncio.new_event_loop()
        self.ui_callback = ui_callback

    def start(self):
        Thread(target=self.loop.run_until_complete, args=(self.run(),), daemon=True).start()

    async def envoyer(self, message):
        if self.writer:
            self.writer.write((json.dumps(message) + "\n").encode())
            await self.writer.drain()

    async def recevoir(self):
        data = await self.reader.readline()
        if not data:
            return None
        return json.loads(data.decode())

    async def run(self):
        try:
            self.reader, self.writer = await asyncio.open_connection(SERVER_IP, PORT)
            while True:
                data = await self.recevoir()
                if data is None:
                    break
                self.ui_callback(data)
        except Exception as e:
            print("Erreur réseau:", e)

class SixQuiPrendUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("6 qui prend - Client Tkinter")
        self.geometry("920x520")

        self.nom = None
        self.main = []
        self.piles = [[] for _ in range(4)]
        self.scores = {}

        self.attente_popup = None

        # Frames
        self.joueur_frame = tk.Frame(self)
        self.joueur_frame.pack(side=tk.TOP, pady=5)

        self.pile_frame = tk.Frame(self)
        self.pile_frame.pack(side=tk.TOP, pady=20)
        self.pile_widgets = []
        for _ in range(4):
            canvas = tk.Canvas(self.pile_frame, width=100, height=220, bg="green", bd=2, relief=tk.RIDGE)
            canvas.pack(side=tk.LEFT, padx=10)
            self.pile_widgets.append(canvas)

        self.main_frame = tk.Frame(self)
        self.main_frame.pack(side=tk.BOTTOM, pady=20)

        # internal event queue (for current update)
        self.current_events = []
        self.processing_events = False

        # Réseau
        self.network = NetworkClient(self.handle_update)
        self.network.start()

    def handle_update(self, data):
        # ensure run in main thread
        self.after(0, lambda: self.process_update(data))

    def process_update(self, data):
        typ = data.get("type")

        # Ferme le popup d'attente s'il existe
        if self.attente_popup:
            self.attente_popup.destroy()
            self.attente_popup = None

        if typ == "start":
            self.nom = data["nom"]
            self.main = [int(x) for x in data["main"]]
            self.piles = data.get("piles", [[] for _ in range(4)])
            self.scores = data.get("scores", {})
            self.update_ui()
            # Au début de partie, le joueur peut jouer
            for btn in self.main_frame.winfo_children():
                btn.config(state="normal")

        elif typ == "update":
            events = data.get("events", [])
            final_piles = data.get("piles", [[] for _ in range(4)])
            final_scores = data.get("scores", {})
            final_main = [int(x) for x in data.get("main", [])]

            # Enchaîne les animations, puis met à jour l'état final
            self.current_events = list(events)
            self.processing_events = True
            self.process_next_event(final_piles, final_scores, final_main)

        elif typ == "your_turn":
            # Nouveau message envoyé par le serveur quand le joueur doit rejouer
            for btn in self.main_frame.winfo_children():
                btn.config(state="normal")
            messagebox.showinfo("Votre tour", "C'est à vous de jouer !")

        elif typ == "wait":
            # Montre une simple info sans désactiver définitivement les boutons
            messagebox.showinfo("Attente", data.get("message", ""))

        elif typ == "invalid":
            messagebox.showwarning("Erreur", data.get("message", ""))
            # Si erreur, on redonne la main
            for btn in self.main_frame.winfo_children():
                btn.config(state="normal")

        elif typ == "choose_pile":
            piles = data.get("piles", [])
            idx = simpledialog.askinteger("Choisir une pile", f"Index pile (0-{len(piles)-1})")
            if idx is not None:
                asyncio.run_coroutine_threadsafe(
                    self.network.envoyer({"type": "choose_pile", "index": idx}),
                    self.network.loop
                )

        elif typ == "end":
            messagebox.showinfo("Fin", f"{data.get('message')}\nScores: {data.get('scores')}")

    def process_next_event(self, final_piles, final_scores, final_main):
        if not self.current_events:
            # finished all events: sync to authoritative state from server
            self.piles = [list(p) for p in final_piles]
            self.scores = dict(final_scores)
            self.main = list(final_main)
            self.update_ui()
            # re-enable interactions (if main not empty)
            for btn in self.main_frame.winfo_children():
                btn.config(state="normal")
            self.processing_events = False
            return

        ev = self.current_events.pop(0)
        ev_type = ev.get("type")
        if ev_type == "add":
            pile_idx = ev["pile"]
            carte = ev["carte"]
            # animate add then locally append for visual continuity
            self.animate_card_to_pile(carte, pile_idx, after_callback=lambda: self.after(300, lambda: self.process_next_event(final_piles, final_scores, final_main)))
        elif ev_type == "clear_and_add":
            pile_idx = ev["pile"]
            carte = ev["carte"]
            # first clear visually, then animate add
            self.animate_clear_pile(pile_idx, after_callback=lambda: self.animate_card_to_pile(carte, pile_idx, after_callback=lambda: self.after(300, lambda: self.process_next_event(final_piles, final_scores, final_main))))
        elif ev_type == "explode":
            pile_idx = ev["pile"]
            # animate removal of removed cards then continue
            removed = ev.get("removed", [])
            self.animate_explode(pile_idx, removed, after_callback=lambda: self.after(300, lambda: self.process_next_event(final_piles, final_scores, final_main)))
        else:
            # unknown event: skip
            print("[DEBUG] Unknown event:", ev)
            self.after(10, lambda: self.process_next_event(final_piles, final_scores, final_main))

    # UI and animations
    def update_ui(self):
        # --- Zone des joueurs et scores ---
        for widget in self.joueur_frame.winfo_children():
            widget.destroy()

        titre = tk.Label(self.joueur_frame, text="Scores :", font=("Arial", 12, "bold"))
        titre.pack(side=tk.LEFT, padx=10)

        for j, s in self.scores.items():
            if j == self.nom:
                # Ton nom → affiché en vert et en gras
                lbl = tk.Label(self.joueur_frame, text=f"{j}: {s}", width=14, fg="green", font=("Arial", 11, "bold"))
            else:
                lbl = tk.Label(self.joueur_frame, text=f"{j}: {s}", width=14)
            lbl.pack(side=tk.LEFT, padx=6)

        # --- Zone des piles ---
        for idx, canvas in enumerate(self.pile_widgets):
            canvas.delete("all")
            canvas_width = int(canvas['width'])
            card_width = 64
            x_center = canvas_width / 2
            y_base = int(canvas['height']) - 10
            y_offset = 40
            # draw stacked cards from bottom upwards
            for i, c in enumerate(self.piles[idx]):
                y = y_base - i * y_offset
                x1 = x_center - card_width / 2
                x2 = x_center + card_width / 2
                canvas.create_rectangle(x1, y - 36, x2, y, fill="white", outline="black")
                canvas.create_text(x_center, y - 18, text=str(c), font=("Arial", 12, "bold"))

        # --- Zone de la main ---
        for widget in self.main_frame.winfo_children():
            widget.destroy()

        # Ajout du label "Votre main" avec votre nom
        tk.Label(self.main_frame, text=f"Votre main ({self.nom})", font=("Arial", 11, "bold"), fg="green").pack(side=tk.TOP)

        for c in self.main:
            btn = tk.Button(self.main_frame, text=str(c), width=6, height=3,
                            command=lambda val=c: self.jouer_carte(val))
            btn.pack(side=tk.LEFT, padx=4)

    def jouer_carte(self, valeur):
        if valeur not in self.main:
            messagebox.showwarning("Erreur", "Carte pas dans la main")
            return
        # disable local buttons and show waiting popup
        for btn in self.main_frame.winfo_children():
            btn.config(state="disabled")
        if self.attente_popup is None:
            self.attente_popup = tk.Toplevel(self)
            self.attente_popup.title("Attente")
            self.attente_popup.geometry("300x90")
            self.attente_popup.transient(self)
            self.attente_popup.grab_set()
            tk.Label(self.attente_popup, text="Carte jouée ! Attendez que les autres joueurs jouent.").pack(expand=True, padx=10, pady=10)
        # send play
        asyncio.run_coroutine_threadsafe(self.network.envoyer({"type": "play", "carte": valeur}), self.network.loop)

    # simple animation helpers: animate falling card, then optionally append to local pile
    def animate_card_to_pile(self, valeur, pile_idx, after_callback=None):
        canvas = self.pile_widgets[pile_idx]
        canvas_width = int(canvas['width'])
        card_width = 64
        x_center = canvas_width / 2
        y_base = int(canvas['height']) - 10
        y_offset = 28

        # compute final y based on current local pile
        y_final = y_base - len(self.piles[pile_idx]) * y_offset
        y_current = 8

        rect = canvas.create_rectangle(x_center - card_width / 2, y_current - 36,
                                       x_center + card_width / 2, y_current,
                                       fill="yellow", outline="black")
        text = canvas.create_text(x_center, y_current - 18, text=str(valeur), font=("Arial", 12, "bold"))

        def step():
            nonlocal y_current
            if y_current < y_final:
                y_current += 6
                canvas.coords(rect, x_center - card_width / 2, y_current - 36, x_center + card_width / 2, y_current)
                canvas.coords(text, x_center, y_current - 18)
                canvas.after(20, step)
            else:
                # append locally to show intermediate state (server will give final authoritative state later)
                self.piles[pile_idx].append(valeur)
                self.update_ui()
                if after_callback:
                    after_callback()

        step()

    def animate_clear_pile(self, pile_idx, after_callback=None):
        canvas = self.pile_widgets[pile_idx]
        print(f"[DEBUG] animate_clear_pile start for pile {pile_idx}, content={self.piles[pile_idx]}")
        # simple flash/fade effect then clear local pile and update UI
        def flash(times=6):
            if times <= 0:
                # clear local pile and restore bg
                self.piles[pile_idx] = []
                self.update_ui()
                canvas.config(bg="green")
                if after_callback:
                    after_callback()
                return
            # toggle bg color
            canvas.config(bg="red" if times % 2 == 0 else "orange")
            canvas.after(120, lambda: flash(times - 1))
        flash()

    def animate_explode(self, pile_idx, removed_cards, after_callback=None):
        canvas = self.pile_widgets[pile_idx]
        print(f"[DEBUG] animate_explode for pile {pile_idx}, removed={removed_cards}")
        # simple flash to show removal; then update UI (server authoritative state will be applied after all events)
        def flash(times=6):
            if times <= 0:
                # leave to final sync
                if after_callback:
                    after_callback()
                return
            canvas.config(bg="purple" if times % 2 == 0 else "green")
            canvas.after(100, lambda: flash(times - 1))
        flash()

if __name__ == "__main__":
    app = SixQuiPrendUI()
    app.mainloop()
