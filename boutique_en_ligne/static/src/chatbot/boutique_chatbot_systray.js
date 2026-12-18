import { Component, proxy } from "@odoo/owl";
import { registry } from "@web/core/registry";

export class BoutiqueChatbotSystray extends Component {
    static template = "boutique_en_ligne.ChatbotSystray";

    setup() {
        this.state = proxy({
            open: false,
            input: "",
            loading: false,
            messages: [],
            suggestions: [
                "Offres budget < 300 TND",
                "Offres budget < 1000 TND",
                "Produits disponibles",
                "Stock faible / Rupture",
                "Résumé boutique",
            ],
        });
    }

    toggle() {
        this.state.open = !this.state.open;
        if (this.state.open && this.state.messages.length === 0) {
            this.sendMessage("bonjour");
        }
    }

    async sendMessage(text) {
        const msg = (text ?? this.state.input).trim();
        if (!msg || this.state.loading) {
            return;
        }
        if (text === undefined) {
            this.state.input = "";
        }
        this.state.messages.push({ sender: "user", text: msg });
        this.state.loading = true;
        try {
            const resp = await fetch("/api/boutique/chatbot", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ message: msg }),
            });
            const data = await resp.json();
            this.state.messages.push({
                sender: "bot",
                text: data.reply || data.error || "Réponse indisponible.",
            });
            if (data.suggestions) {
                this.state.suggestions = data.suggestions;
            }
        } catch (err) {
            this.state.messages.push({
                sender: "bot",
                text: "Erreur de communication avec l'API Chatbot.",
            });
        } finally {
            this.state.loading = false;
        }
    }

    onSubmit(ev) {
        ev.preventDefault();
        this.sendMessage();
    }
}

registry.category("systray").add(
    "boutique_en_ligne.chatbot",
    { Component: BoutiqueChatbotSystray },
    { sequence: 25 }
);
