/**
 * Client API Odoo 20 pour l'application web Boutique en Ligne.
 * Consomme directement les endpoints REST/JSON exposés par Odoo (/api/boutique/...).
 */
class OdooBoutiqueAPI {
    constructor() {
        const defaultBase =
            window.location.protocol === 'file:' || window.location.port !== '8070'
                ? 'http://localhost:8070'
                : window.location.origin;
        this.baseUrl = localStorage.getItem('odoo_api_base') || defaultBase;
        this.logs = [];
        this.onLogListeners = [];
    }

    setBaseUrl(url) {
        this.baseUrl = url.replace(/\/+$/, '');
        localStorage.setItem('odoo_api_base', this.baseUrl);
    }

    onLog(callback) {
        this.onLogListeners.push(callback);
    }

    _recordLog(method, endpoint, status, payload, response) {
        const entry = {
            time: new Date().toLocaleTimeString(),
            method,
            endpoint,
            status,
            payload,
            response,
        };
        this.logs.unshift(entry);
        if (this.logs.length > 25) this.logs.pop();
        this.onLogListeners.forEach((cb) => cb(this.logs));
    }

    async request(method, path, body = null) {
        const url = `${this.baseUrl}${path}`;
        const options = {
            method,
            headers: { 'Content-Type': 'application/json' },
        };
        if (body !== null) {
            options.body = JSON.stringify(body);
        }

        const res = await fetch(url, options);
        const data = await res.json();
        this._recordLog(method, path, res.status, body, data);

        if (!res.ok || data.success === false) {
            throw new Error(data.error || `Erreur HTTP ${res.status}`);
        }
        return data;
    }

    health() {
        return this.request('GET', '/api/boutique/health');
    }

    getDashboard() {
        return this.request('GET', '/api/boutique/dashboard');
    }

    getCategories() {
        return this.request('GET', '/api/boutique/categories');
    }

    getProduits({ categorie_id = '', search = '', etat_stock = '', sort = 'name' } = {}) {
        const params = new URLSearchParams();
        if (categorie_id) params.set('categorie_id', categorie_id);
        if (search) params.set('search', search);
        if (etat_stock) params.set('etat_stock', etat_stock);
        if (sort) params.set('sort', sort);
        const qs = params.toString();
        return this.request('GET', `/api/boutique/produits${qs ? '?' + qs : ''}`);
    }

    createCommande(orderPayload) {
        return this.request('POST', '/api/boutique/commandes', orderPayload);
    }

    getCommande(refOrId) {
        return this.request('GET', `/api/boutique/commandes/${encodeURIComponent(refOrId)}`);
    }

    executeCommandeAction(cmdId, action) {
        return this.request('POST', `/api/boutique/commandes/${cmdId}/action`, { action });
    }

    getCommandePdfUrl(cmdId) {
        return `${this.baseUrl}/api/boutique/commandes/${cmdId}/pdf`;
    }

    askChatbot(message) {
        return this.request('POST', '/api/boutique/chatbot', { message });
    }
}

window.odooApi = new OdooBoutiqueAPI();