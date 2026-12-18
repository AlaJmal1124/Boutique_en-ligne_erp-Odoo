(() => {
    const state = {
        produits: [],
        categories: [],
        cart: JSON.parse(localStorage.getItem('boutique_cart') || '[]'),
        filters: {
            categorie_id: '',
            search: '',
            etat_stock: '',
            sort: 'name',
        },
    };

    const $ = (id) => document.getElementById(id);

    const STOCK_LABELS = {
        disponible: 'Disponible',
        faible: 'Stock faible',
        rupture: 'Rupture',
    };

    const STATE_LABELS = {
        panier: 'Panier',
        valide: 'Validée',
        paye: 'Payée',
        livre: 'Livrée',
        annule: 'Annulée',
    };

    function formatTND(val) {
        return `${Number(val || 0).toFixed(3)} TND`;
    }

    function getCartTotalTTC() {
        const ht = state.cart.reduce((sum, item) => sum + item.prix_unitaire * item.quantite, 0);
        return Math.round(ht * 1.19 * 1000) / 1000;
    }

    function updatePaymentSummary(total = getCartTotalTTC()) {
        const input = $('advance-payment-amount');
        input.max = total.toFixed(3);
        const rawAmount = input.value.trim();
        const amount = Number(rawAmount);
        $('balance-summary').textContent = rawAmount && Number.isFinite(amount) && amount > 0 && amount <= total
            ? `Reste à payer à la livraison : ${formatTND(Math.round((total - amount) * 1000) / 1000)}`
            : `Saisissez une avance entre 0.001 et ${formatTND(total)}.`;
    }

    function updateOtherPaymentModeField() {
        const details = $('balance-payment-details');
        const isOther = $('balance-payment-mode').value === 'autre';
        details.classList.toggle('hidden', !isOther);
        details.required = isOther;
        if (!isOther) details.value = '';
    }

    function escapeHtml(str) {
        return String(str ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function showToast(message, type = 'info') {
        const container = $('toast-container');
        const toast = document.createElement('div');
        toast.className = `toast toast-${type}`;
        toast.textContent = message;
        container.appendChild(toast);
        setTimeout(() => toast.remove(), 3800);
    }

    function saveCart() {
        localStorage.setItem('boutique_cart', JSON.stringify(state.cart));
        updateCartUI();
    }

    async function checkApiHealth() {
        const pill = $('api-status-pill');
        const text = $('api-status-text');
        try {
            const info = await window.odooApi.health();
            pill.className = 'status-pill status-ok';
            text.textContent = `Odoo ${info.odoo_version} (${info.db || 'connecté'})`;
        } catch (err) {
            pill.className = 'status-pill status-err';
            text.textContent = 'API Odoo déconnectée';
        }
    }

    async function loadCategories() {
        try {
            const data = await window.odooApi.getCategories();
            state.categories = data.categories || [];
            renderCategories();
        } catch (err) {
            console.error(err);
        }
    }

    function renderCategories() {
        const container = $('category-pills');
        container.innerHTML = '';

        const allBtn = document.createElement('button');
        allBtn.className = `pill ${state.filters.categorie_id === '' ? 'active' : ''}`;
        allBtn.textContent = 'Toutes les catégories';
        allBtn.onclick = () => {
            state.filters.categorie_id = '';
            renderCategories();
            loadProduits();
        };
        container.appendChild(allBtn);

        state.categories.forEach((cat) => {
            const btn = document.createElement('button');
            btn.className = `pill ${String(state.filters.categorie_id) === String(cat.id) ? 'active' : ''}`;
            btn.textContent = `${cat.name} (${cat.nb_produits})`;
            btn.onclick = () => {
                state.filters.categorie_id = String(cat.id);
                renderCategories();
                loadProduits();
            };
            container.appendChild(btn);
        });
    }

    async function loadProduits() {
        const grid = $('product-grid');
        $('catalog-count').textContent = 'Chargement depuis Odoo...';
        try {
            const data = await window.odooApi.getProduits(state.filters);
            state.produits = data.produits || [];
            $('catalog-count').textContent = `${state.produits.length} produit(s) trouvé(s)`;
            renderProduits();
        } catch (err) {
            $('catalog-count').textContent = 'Erreur de chargement';
            grid.innerHTML = `
                <div class="empty-state">
                    <h3>Impossible de joindre l'API Odoo</h3>
                    <p class="muted">${err.message}</p>
                </div>`;
        }
    }

    function renderProduits() {
        const grid = $('product-grid');
        if (!state.produits.length) {
            grid.innerHTML = `
                <div class="empty-state">
                    <h3>Aucun produit disponible</h3>
                    <p class="muted">Ajoutez des produits dans Odoo ou modifiez vos filtres de recherche.</p>
                </div>`;
            return;
        }

        grid.innerHTML = '';
        state.produits.forEach((prod) => {
            const card = document.createElement('article');
            card.className = 'product-card';
            card.tabIndex = 0;
            card.setAttribute('aria-label', `Voir les détails de ${prod.name}`);

            const imgSrc = prod.image_url ? `${window.odooApi.baseUrl}${prod.image_url}` : null;
            const mediaHtml = imgSrc
                ? `<img src="${imgSrc}" alt="${escapeHtml(prod.name)}" loading="lazy" decoding="async" onerror="this.outerHTML='<div class=\\'product-placeholder\\'>📦</div>'">`
                : `<div class="product-placeholder">📦</div>`;

            const tagsHtml = (prod.etiquettes || [])
                .map((t) => `<span class="tag-chip">${escapeHtml(t.name)}</span>`)
                .join('');

            const isOut = prod.stock <= 0 || prod.etat_stock === 'rupture';

            card.innerHTML = `
                <div class="product-media">
                    ${mediaHtml}
                    <span class="stock-badge stock-${escapeHtml(prod.etat_stock)}">
                        ${escapeHtml(STOCK_LABELS[prod.etat_stock] || prod.etat_stock)} (${prod.stock})
                    </span>
                </div>
                <div class="product-body">
                    <div class="product-meta">
                        <span>${escapeHtml(prod.reference)}</span>
                        <span>${escapeHtml(prod.categorie ? prod.categorie.name : 'Sans catégorie')}</span>
                    </div>
                    <h3 class="product-title">${escapeHtml(prod.name)}</h3>
                    <p class="product-desc">${escapeHtml(prod.description || 'Produit disponible dans notre boutique Odoo.')}</p>
                    ${tagsHtml ? `<div class="tags-row">${tagsHtml}</div>` : ''}
                    <div class="product-footer">
                        <span class="product-price">${formatTND(prod.prix_unitaire)}</span>
                        <button class="btn btn-primary" type="button" ${isOut ? 'disabled' : ''}>
                            ${isOut ? 'Indisponible' : '+ Panier'}
                        </button>
                    </div>
                </div>
            `;

            const btn = card.querySelector('button');
            if (!isOut) {
                btn.onclick = (event) => {
                    event.stopPropagation();
                    addToCart(prod);
                };
            }
            card.addEventListener('click', (event) => {
                if (!event.target.closest('button, a')) {
                    openProductDetails(prod);
                }
            });
            card.addEventListener('keydown', (event) => {
                if (event.target === card && (event.key === 'Enter' || event.key === ' ')) {
                    event.preventDefault();
                    openProductDetails(prod);
                }
            });
            grid.appendChild(card);
        });
    }

    function openProductDetails(prod) {
        const detail = $('product-detail-content');
        const imageUrl = prod.image_url ? `${window.odooApi.baseUrl}${prod.image_url}` : '';
        const stockState = ['disponible', 'faible', 'rupture'].includes(prod.etat_stock)
            ? prod.etat_stock
            : 'rupture';
        const stockLabel = STOCK_LABELS[stockState] || 'Indisponible';
        const isOut = prod.stock <= 0 || stockState === 'rupture';
        const category = prod.categorie ? prod.categorie.name : 'Sans catégorie';
        const tagsHtml = (prod.etiquettes || [])
            .map((tag) => `<span class="tag-chip">${escapeHtml(tag.name)}</span>`)
            .join('');
        const imageHtml = imageUrl
            ? `<img class="product-detail-image" src="${escapeHtml(imageUrl)}" alt="${escapeHtml(prod.name)}" decoding="async">`
            : '<div class="product-placeholder product-detail-placeholder">📦</div>';

        detail.innerHTML = `
            <div class="product-detail-visual">
                ${imageHtml}
                <span class="stock-badge stock-${stockState}">${escapeHtml(stockLabel)} · ${escapeHtml(prod.stock)}</span>
                <span class="product-detail-visual-caption">Sélection de la boutique</span>
            </div>
            <div class="product-detail-info">
                <span class="product-detail-kicker">FICHE PRODUIT · ${escapeHtml(prod.reference)}</span>
                <h2 id="product-detail-title">${escapeHtml(prod.name)}</h2>
                <p class="product-detail-description">${escapeHtml(prod.description || 'Un produit soigneusement sélectionné pour votre boutique.')}</p>
                ${tagsHtml ? `<div class="tags-row product-detail-tags">${tagsHtml}</div>` : ''}
                <div class="product-detail-specs">
                    <div class="product-detail-spec">
                        <span>Catégorie</span>
                        <strong>${escapeHtml(category)}</strong>
                    </div>
                    <div class="product-detail-spec">
                        <span>Référence</span>
                        <strong>${escapeHtml(prod.reference)}</strong>
                    </div>
                    <div class="product-detail-spec">
                        <span>Disponibilité</span>
                        <strong>${escapeHtml(stockLabel)}</strong>
                    </div>
                    <div class="product-detail-spec">
                        <span>Stock disponible</span>
                        <strong>${escapeHtml(prod.stock)} unité(s)</strong>
                    </div>
                </div>
                <div class="product-detail-purchase">
                    <div>
                        <span class="product-detail-price-label">Prix de vente</span>
                        <strong class="product-detail-price">${formatTND(prod.prix_unitaire)}</strong>
                    </div>
                    <button id="btn-detail-add-to-cart" class="btn btn-primary" type="button" ${isOut ? 'disabled' : ''}>
                        ${isOut ? 'Indisponible' : 'Ajouter au panier'}
                    </button>
                </div>
                <p class="product-detail-note">Commande traitée et synchronisée avec Odoo.</p>
            </div>
        `;

        const image = detail.querySelector('.product-detail-image');
        if (image) {
            image.addEventListener('error', () => {
                const placeholder = document.createElement('div');
                placeholder.className = 'product-placeholder product-detail-placeholder';
                placeholder.textContent = '📦';
                image.replaceWith(placeholder);
            }, { once: true });
        }

        const addButton = $('btn-detail-add-to-cart');
        if (!isOut) {
            addButton.onclick = () => addToCart(prod);
        }
        $('product-modal').classList.remove('hidden');
        $('btn-close-product').focus();
    }

    function closeProductDetails() {
        $('product-modal').classList.add('hidden');
    }

    function addToCart(prod) {
        const existing = state.cart.find((item) => item.produit_id === prod.id);
        if (existing) {
            if (existing.quantite >= prod.stock) {
                showToast(`Stock maximum atteint pour ${prod.name} (${prod.stock}).`, 'error');
                return;
            }
            existing.quantite += 1;
        } else {
            state.cart.push({
                produit_id: prod.id,
                name: prod.name,
                reference: prod.reference,
                prix_unitaire: prod.prix_unitaire,
                stock: prod.stock,
                image_url: prod.image_url || null,
                quantite: 1,
            });
        }
        saveCart();
        showToast(`${prod.name} ajouté au panier`, 'success');
    }

    function updateCartUI() {
        const totalQty = state.cart.reduce((sum, i) => sum + i.quantite, 0);
        $('cart-count').textContent = totalQty;

        const container = $('cart-items');
        if (!state.cart.length) {
            container.innerHTML = `<p class="muted">Votre panier est vide. Ajoutez des produits depuis le catalogue.</p>`;
            $('total-ht').textContent = formatTND(0);
            $('total-tva').textContent = formatTND(0);
            $('total-ttc').textContent = formatTND(0);
            updatePaymentSummary(0);
            return;
        }

        container.innerHTML = '';
        let ht = 0;
        state.cart.forEach((item, idx) => {
            const sub = item.prix_unitaire * item.quantite;
            ht += sub;
            const row = document.createElement('div');
            row.className = 'cart-item';
            const thumbUrl = item.image_url ? `${window.odooApi.baseUrl}${item.image_url}` : null;
            const thumbHtml = thumbUrl
                ? `<img class="cart-item-thumb" src="${thumbUrl}" alt="${escapeHtml(item.name)}" onerror="this.style.display='none'">`
                : '';
            row.innerHTML = `
                ${thumbHtml}
                <div class="cart-item-info">
                    <strong>${escapeHtml(item.name)}</strong>
                    <span class="muted small">${formatTND(item.prix_unitaire)} × ${item.quantite} = ${formatTND(sub)}</span>
                </div>
                <div class="cart-item-controls">
                    <button class="qty-btn" type="button" data-action="dec">-</button>
                    <span>${item.quantite}</span>
                    <button class="qty-btn" type="button" data-action="inc">+</button>
                    <button class="qty-btn" type="button" data-action="del" title="Supprimer">🗑️</button>
                </div>
            `;
            row.querySelector('[data-action="dec"]').onclick = () => {
                if (item.quantite > 1) item.quantite -= 1;
                else state.cart.splice(idx, 1);
                saveCart();
            };
            row.querySelector('[data-action="inc"]').onclick = () => {
                if (item.quantite < item.stock) {
                    item.quantite += 1;
                    saveCart();
                } else {
                    showToast(`Stock maximum atteint (${item.stock}).`, 'error');
                }
            };
            row.querySelector('[data-action="del"]').onclick = () => {
                state.cart.splice(idx, 1);
                saveCart();
            };
            container.appendChild(row);
        });

        const tva = ht * 0.19;
        const ttc = ht + tva;
        $('total-ht').textContent = formatTND(ht);
        $('total-tva').textContent = formatTND(tva);
        $('total-ttc').textContent = formatTND(ttc);
        updatePaymentSummary(ttc);
    }

    async function submitOrder(e) {
        e.preventDefault();
        if (!state.cart.length) {
            showToast('Votre panier est vide.', 'error');
            return;
        }

        const clientName = $('client-name').value.trim();
        const clientEmail = $('client-email').value.trim();
        const clientPhone = $('client-phone').value.trim();
        const clientCity = $('client-city').value.trim();
        const clientStreet = $('client-street').value.trim();
        const depositAmount = Number($('advance-payment-amount').value);
        const paymentModeSolde = $('balance-payment-mode').value.trim();
        const paymentModeSoldeDetails = $('balance-payment-details').value.trim();
        const orderNote = $('order-note').value.trim();
        const orderTotal = getCartTotalTTC();

        if (!clientName || !clientEmail || !clientPhone || !clientCity || !clientStreet || !paymentModeSolde || !orderNote) {
            showToast('Veuillez remplir tous les champs obligatoires du panier.', 'error');
            return;
        }
        if (!Number.isFinite(depositAmount) || depositAmount <= 0 || depositAmount > orderTotal) {
            showToast('Le montant de l’avance doit être supérieur à zéro et ne pas dépasser le total TTC.', 'error');
            return;
        }
        if (paymentModeSolde === 'autre' && !paymentModeSoldeDetails) {
            showToast('Veuillez préciser le mode de paiement du solde.', 'error');
            $('balance-payment-details').focus();
            return;
        }

        const btn = $('btn-submit-order');
        btn.disabled = true;
        btn.textContent = 'Enregistrement dans Odoo...';

        const payload = {
            client: {
                name: clientName,
                email: clientEmail,
                phone: clientPhone,
                city: clientCity,
                street: clientStreet,
            },
            montant_avance: Math.round(depositAmount * 1000) / 1000,
            mode_paiement_solde: paymentModeSolde,
            mode_paiement_solde_details: paymentModeSoldeDetails,
            note: orderNote,
            lignes: state.cart.map((i) => ({
                produit_id: i.produit_id,
                quantite: i.quantite,
                remise: 0,
            })),
        };

        try {
            const res = await window.odooApi.createCommande(payload);
            const trackingCode = res.commande.code_suivi || res.commande.name;
            localStorage.setItem('boutique_last_order_tracking', trackingCode);
            state.cart = [];
            saveCart();
            closeCart();
            openTrackModalWithOrder(res.commande);
        } catch (err) {
            showToast(err.message, 'error');
        } finally {
            btn.disabled = false;
            btn.textContent = 'Enregistrer la commande';
        }
    }

    function renderTrackedOrder(cmd) {
        const steps = ['panier', 'valide', 'paye', 'livre'];
        const currentIdx = steps.indexOf(cmd.state);

        const stepperHtml = cmd.state === 'annule'
            ? `<div class="stepper"><div class="step active" style="background:#ef4444;">Commande Annulée</div></div>`
            : `<div class="stepper">
                ${steps.map((s, i) => {
                    const cls = i < currentIdx ? 'done' : i === currentIdx ? 'active' : '';
                    return `<div class="step ${cls}">${STATE_LABELS[s]}</div>`;
                }).join('')}
               </div>`;

        const linesHtml = (cmd.lignes || [])
            .map((l) => `
                <div class="total-row">
                    <span>${escapeHtml(l.produit_name)} × ${escapeHtml(l.quantite)}</span>
                    <strong>${formatTND(l.sous_total)}</strong>
                </div>`)
            .join('');

        const adminWorkflowMessages = {
            valide: 'Votre commande est validée. Le paiement et la livraison sont pris en charge par notre équipe.',
            paye: 'Le paiement est enregistré. La livraison est prise en charge par notre équipe.',
            livre: 'Votre commande a été livrée.',
            annule: 'Votre commande a été annulée par notre équipe.',
        };
        let workflowMessage = adminWorkflowMessages[cmd.state];
        if (cmd.montant_avance_demande > 0) {
            if (cmd.etat_paiement_avance === 'paye' && cmd.montant_restant > 0) {
                workflowMessage = cmd.state === 'livre'
                    ? `Votre commande est livrée. Il reste ${formatTND(cmd.montant_restant)} à régler.`
                    : `Votre avance est confirmée. Le solde de ${formatTND(cmd.montant_restant)} est à régler à la livraison.`;
            } else if (cmd.etat_paiement_avance === 'paye') {
                workflowMessage = 'Votre avance couvre le total de la commande. Le paiement est confirmé.';
            } else if (cmd.etat_paiement_avance === 'echoue') {
                workflowMessage = "Le paiement de l'avance n'a pas été confirmé. Contactez notre équipe pour la suite.";
            } else {
                workflowMessage = "L'administrateur vous contactera pour organiser le règlement de l'avance et la confirmera après vérification.";
            }
        }
        const modePaiementSoldeLabels = {
            virement: 'Virement bancaire',
            especes: 'Espèces à la livraison',
            carte_tpe: 'Carte via terminal',
            autre: cmd.mode_paiement_solde_details || 'Autre',
        };
        const paymentSummaryHtml = cmd.montant_avance_demande > 0
            ? `<div class="totals-box order-payment-summary">
                <div class="total-row"><span>Avance demandée</span><strong>${formatTND(cmd.montant_avance_demande)}</strong></div>
                <div class="total-row"><span>Avance confirmée</span><span>${formatTND(cmd.montant_avance_paye)}</span></div>
                <div class="total-row"><span>Mode prévu pour le solde</span><span>${escapeHtml(modePaiementSoldeLabels[cmd.mode_paiement_solde] || '')}</span></div>
                <div class="total-row grand-total"><span>Solde après avance demandée</span><strong>${formatTND(cmd.montant_solde_prevu)}</strong></div>
            </div>`
            : '';

        const box = $('track-result');
        box.innerHTML = `
            <div class="total-row">
                <div>
                    <strong>Commande ${escapeHtml(cmd.name)}</strong>
                    ${cmd.code_suivi ? `<span class="tag-chip" style="margin-left:6px;">ID suivi : ${escapeHtml(cmd.code_suivi)}</span>` : ''}
                </div>
                <span class="tag-chip">${STATE_LABELS[cmd.state] || cmd.state}</span>
            </div>
            <div class="muted small">Client : ${cmd.client ? escapeHtml(cmd.client.name) : ''} (${cmd.client ? escapeHtml(cmd.client.email) : ''})</div>
            ${stepperHtml}
            <div style="margin: 12px 0;">${linesHtml}</div>
            <div class="totals-box">
                <div class="total-row"><span>Montant HT</span><span>${formatTND(cmd.montant_ht)}</span></div>
                <div class="total-row"><span>TVA (${cmd.taux_tva}%)</span><span>${formatTND(cmd.montant_tva)}</span></div>
                <div class="total-row grand-total"><span>Total TTC</span><strong>${formatTND(cmd.montant_ttc)}</strong></div>
            </div>
            ${paymentSummaryHtml}
            ${workflowMessage ? `<div class="order-admin-notice">${escapeHtml(workflowMessage)}</div>` : ''}
            <div class="order-detail-actions">
                <a class="btn btn-outline" href="${window.odooApi.getCommandePdfUrl(cmd.id)}" target="_blank" rel="noopener">📄 Télécharger PDF</a>
            </div>
        `;
    }

    function openTrackModalWithOrder(cmd) {
        $('track-modal').classList.remove('hidden');
        $('track-input').value = cmd.code_suivi || cmd.name;
        renderTrackedOrder(cmd);
    }

    function renderApiLogs(logs) {
        const container = $('api-logs');
        if (!logs.length) {
            container.innerHTML = '<p class="muted">Aucun appel API enregistré pour le moment.</p>';
            return;
        }
        container.innerHTML = logs.map((l) => `
            <div class="api-log-entry">
                <div class="total-row">
                    <strong>${escapeHtml(l.method)} ${escapeHtml(l.endpoint)}</strong>
                    <span class="tag-chip">HTTP ${l.status} • ${escapeHtml(l.time)}</span>
                </div>
                <pre>${escapeHtml(JSON.stringify(l.response, null, 2).slice(0, 900))}</pre>
            </div>
        `).join('');
    }

    async function loadDashboard() {
        const body = $('dashboard-body');
        body.innerHTML = '<p class="muted">Chargement des statistiques en direct depuis Odoo...</p>';
        try {
            const data = await window.odooApi.getDashboard();
            const k = data.kpis || {};
            const states = data.states || {};
            const totalCmds = k.nb_commandes_total || 1;

            const stateColors = {
                panier: '#94a3b8',
                valide: '#4f46e5',
                paye: '#10b981',
                livre: '#059669',
                annule: '#ef4444',
            };

            const statesHtml = Object.keys(STATE_LABELS).map((key) => {
                const count = states[key] || 0;
                const pct = Math.round((count / totalCmds) * 100);
                return `
                    <div class="dash-bar-row">
                        <div class="dash-bar-head">
                            <span>${STATE_LABELS[key]}</span>
                            <strong>${count} (${pct}%)</strong>
                        </div>
                        <div class="dash-bar-track">
                            <div class="dash-bar-fill" style="width:${pct}%; background:${stateColors[key]};"></div>
                        </div>
                    </div>
                `;
            }).join('');

            const maxCatCa = Math.max(1, ...(data.categories || []).map((c) => c.ca_ttc || 0));
            const catsHtml = (data.categories || []).length
                ? data.categories.map((c) => {
                    const pct = Math.round(((c.ca_ttc || 0) / maxCatCa) * 100);
                    return `
                        <div class="dash-bar-row">
                            <div class="dash-bar-head">
                                <span>${escapeHtml(c.name)} (${c.nb_produits} prod.)</span>
                                <strong>${formatTND(c.ca_ttc)}</strong>
                            </div>
                            <div class="dash-bar-track">
                                <div class="dash-bar-fill" style="width:${pct}%;"></div>
                            </div>
                        </div>
                    `;
                }).join('')
                : '<p class="muted small">Aucune catégorie enregistrée.</p>';

            const topHtml = (data.top_produits || []).length
                ? data.top_produits.map((p, i) => `
                    <div class="dash-list-row">
                        <div>
                            <strong>#${i + 1} ${escapeHtml(p.name)}</strong>
                            <div class="muted small">${escapeHtml(p.reference)} • Stock : ${p.stock}</div>
                        </div>
                        <div style="text-align:right;">
                            <strong>${p.quantite_vendue} vendu(s)</strong>
                            <div class="muted small">${formatTND(p.prix_unitaire)}</div>
                        </div>
                    </div>
                `).join('')
                : '<p class="muted small">Aucune vente enregistrée.</p>';

            const alertesHtml = (data.alertes_stock || []).length
                ? data.alertes_stock.map((p) => `
                    <div class="dash-list-row">
                        <div>
                            <strong>${escapeHtml(p.name)}</strong>
                            <div class="muted small">${escapeHtml(p.reference)} • Seuil : ${p.seuil_alerte}</div>
                        </div>
                        <span class="tag-chip">${p.stock <= 0 ? '🔴 Rupture' : `🟠 Stock: ${p.stock}`}</span>
                    </div>
                `).join('')
                : '<p class="muted small">🟢 Tous les produits ont un stock sain.</p>';

            const recentHtml = (data.recent_commandes || []).length
                ? data.recent_commandes.map((c) => `
                    <div class="dash-list-row">
                        <div>
                            <button class="dash-order-btn" type="button" data-dash-cmd="${c.id}">${escapeHtml(c.code_suivi || c.name)}</button>
                            <div class="muted small">${escapeHtml(c.client_name)} • ${c.nb_articles} art.</div>
                        </div>
                        <div style="text-align:right;">
                            <strong>${formatTND(c.montant_ttc)}</strong>
                            <div class="muted small">${STATE_LABELS[c.state] || c.state}</div>
                        </div>
                    </div>
                `).join('')
                : '<p class="muted small">Aucune commande enregistrée.</p>';

            body.innerHTML = `
                <div class="dash-kpis">
                    <div class="dash-kpi">
                        <div class="dash-kpi-label">Chiffre d'affaires TTC</div>
                        <div class="dash-kpi-value">${formatTND(k.ca_total_ttc)}</div>
                        <div class="dash-kpi-sub">${k.nb_commandes || 0} commande(s) confirmée(s)</div>
                    </div>
                    <div class="dash-kpi">
                        <div class="dash-kpi-label">Panier moyen TTC</div>
                        <div class="dash-kpi-value">${formatTND(k.panier_moyen_ttc)}</div>
                        <div class="dash-kpi-sub">${k.nb_commandes_total || 0} commande(s) au total</div>
                    </div>
                    <div class="dash-kpi">
                        <div class="dash-kpi-label">Catalogue Produits</div>
                        <div class="dash-kpi-value">${k.nb_produits || 0}</div>
                        <div class="dash-kpi-sub">${k.nb_disponible || 0} dispo • ${k.nb_faible || 0} faible • ${k.nb_rupture || 0} rupture</div>
                    </div>
                    <div class="dash-kpi">
                        <div class="dash-kpi-label">Clients &amp; Catégories</div>
                        <div class="dash-kpi-value">${k.nb_clients || 0} clients</div>
                        <div class="dash-kpi-sub">${k.nb_categories || 0} catégorie(s) active(s)</div>
                    </div>
                </div>

                <div class="dash-grid">
                    <div class="dash-card">
                        <h4>📦 Commandes par statut</h4>
                        ${statesHtml}
                    </div>
                    <div class="dash-card">
                        <h4>🏷️ Chiffre d'affaires par catégorie</h4>
                        ${catsHtml}
                    </div>
                </div>

                <div class="dash-grid">
                    <div class="dash-card">
                        <h4>🔥 Top produits</h4>
                        ${topHtml}
                    </div>
                    <div class="dash-card">
                        <h4>⚠️ Alertes stock &amp; Dernières commandes</h4>
                        ${alertesHtml}
                        <hr style="border:none;border-top:1px solid var(--border);margin:12px 0;">
                        ${recentHtml}
                    </div>
                </div>
            `;

            body.querySelectorAll('[data-dash-cmd]').forEach((btn) => {
                btn.onclick = async () => {
                    const ref = btn.getAttribute('data-dash-cmd');
                    try {
                        const res = await window.odooApi.getCommande(ref);
                        $('dashboard-modal').classList.add('hidden');
                        openTrackModalWithOrder(res.commande);
                    } catch (err) {
                        showToast(err.message, 'error');
                    }
                };
            });
        } catch (err) {
            body.innerHTML = `<p style="color:#991b1b;">Erreur lors du chargement du dashboard : ${escapeHtml(err.message)}</p>`;
        }
    }

    function openCart() {
        $('cart-overlay').classList.remove('hidden');
        $('cart-drawer').classList.remove('hidden');
    }

    function closeCart() {
        $('cart-overlay').classList.add('hidden');
        $('cart-drawer').classList.add('hidden');
    }

    // Bind events
    $('btn-open-dashboard').onclick = () => {
        $('dashboard-modal').classList.remove('hidden');
        loadDashboard();
    };
    $('btn-close-dashboard').onclick = () => $('dashboard-modal').classList.add('hidden');
    $('btn-refresh-dashboard').onclick = loadDashboard;

    $('btn-open-cart').onclick = openCart;
    $('btn-close-cart').onclick = closeCart;
    $('cart-overlay').onclick = closeCart;

    $('btn-open-track').onclick = () => $('track-modal').classList.remove('hidden');
    $('btn-close-track').onclick = () => $('track-modal').classList.add('hidden');

    $('btn-close-product').onclick = closeProductDetails;
    $('product-modal').addEventListener('click', (event) => {
        if (event.target === $('product-modal')) {
            closeProductDetails();
        }
    });
    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape' && !$('product-modal').classList.contains('hidden')) {
            closeProductDetails();
        }
    });

    $('btn-open-api').onclick = () => {
        $('api-base-input').value = window.odooApi.baseUrl;
        renderApiLogs(window.odooApi.logs);
        $('api-modal').classList.remove('hidden');
    };
    $('btn-close-api').onclick = () => $('api-modal').classList.add('hidden');

    $('btn-save-api').onclick = async () => {
        window.odooApi.setBaseUrl($('api-base-input').value);
        await checkApiHealth();
        await loadCategories();
        await loadProduits();
        showToast('Connexion API mise à jour', 'success');
    };

    $('track-form').onsubmit = async (e) => {
        e.preventDefault();
        const ref = $('track-input').value.trim();
        if (!ref) return;
        try {
            const res = await window.odooApi.getCommande(ref);
            renderTrackedOrder(res.commande);
        } catch (err) {
            $('track-result').innerHTML = `<p style="color:#991b1b;">${err.message}</p>`;
        }
    };

    $('checkout-form').onsubmit = submitOrder;
    $('advance-payment-amount').oninput = () => updatePaymentSummary();
    $('balance-payment-mode').onchange = updateOtherPaymentModeField;
    updateOtherPaymentModeField();

    let searchTimer = null;
    $('search-input').oninput = (e) => {
        clearTimeout(searchTimer);
        searchTimer = setTimeout(() => {
            state.filters.search = e.target.value;
            loadProduits();
        }, 250);
    };

    $('stock-filter').onchange = (e) => {
        state.filters.etat_stock = e.target.value;
        loadProduits();
    };

    $('sort-select').onchange = (e) => {
        state.filters.sort = e.target.value;
        loadProduits();
    };

    $('btn-refresh').onclick = () => {
        checkApiHealth();
        loadCategories();
        loadProduits();
    };

    window.odooApi.onLog(renderApiLogs);
    $('link-odoo-admin').href = `${window.odooApi.baseUrl}/boutique/start`;

    // ==================== Chatbot Logic ====================
    let chatbotInitialized = false;

    function appendChatMessage(sender, text, { produits = [], commande = null } = {}) {
        const container = $('chatbot-messages');
        const bubble = document.createElement('div');
        bubble.className = `chat-msg chat-msg-${sender}`;
        bubble.textContent = text;

        if (produits && produits.length) {
            produits.forEach((p) => {
                const mini = document.createElement('div');
                mini.className = 'chat-mini-card';
                const canBuy = p.stock > 0 && p.etat_stock !== 'rupture';
                mini.innerHTML = `
                    <div>
                        <strong>${escapeHtml(p.name)}</strong>
                        <span>${formatTND(p.prix_unitaire)} • Stock: ${p.stock}</span>
                    </div>
                    <button class="btn btn-primary" type="button" style="padding:5px 10px;font-size:0.76rem;" ${canBuy ? '' : 'disabled'}>
                        ${canBuy ? '+ Panier' : 'Rupture'}
                    </button>
                `;
                if (canBuy) {
                    mini.querySelector('button').onclick = () => addToCart(p);
                }
                bubble.appendChild(mini);
            });
        }

        if (commande) {
            const cmdBtn = document.createElement('button');
            cmdBtn.className = 'btn btn-outline';
            cmdBtn.type = 'button';
            cmdBtn.style.cssText = 'margin-top:8px;padding:5px 10px;font-size:0.78rem;width:100%;';
            cmdBtn.textContent = `📦 Ouvrir le suivi de ${commande.name}`;
            cmdBtn.onclick = () => openTrackModalWithOrder(commande);
            bubble.appendChild(cmdBtn);
        }

        container.appendChild(bubble);
        container.scrollTop = container.scrollHeight;
    }

    function renderChatSuggestions(suggestions) {
        const box = $('chatbot-suggestions');
        box.innerHTML = '';
        (suggestions || []).forEach((label) => {
            const chip = document.createElement('button');
            chip.className = 'chat-chip';
            chip.type = 'button';
            chip.textContent = label;
            chip.onclick = () => sendChatMessage(label);
            box.appendChild(chip);
        });
    }

    async function sendChatMessage(message) {
        const clean = (message || '').trim();
        if (!clean) return;
        appendChatMessage('user', clean);
        try {
            const res = await window.odooApi.askChatbot(clean);
            appendChatMessage('bot', res.reply, {
                produits: res.produits || [],
                commande: res.commande || null,
            });
            renderChatSuggestions(res.suggestions);
        } catch (err) {
            appendChatMessage('bot', `Erreur de connexion à Odoo : ${err.message}`);
        }
    }

    function toggleChatbot(forceOpen = null) {
        const panel = $('chatbot-panel');
        const shouldOpen = forceOpen !== null ? forceOpen : panel.classList.contains('hidden');
        panel.classList.toggle('hidden', !shouldOpen);
        if (shouldOpen && !chatbotInitialized) {
            chatbotInitialized = true;
            sendChatMessage('bonjour');
        }
        if (shouldOpen) {
            $('chatbot-input').focus();
        }
    }

    $('chatbot-fab').onclick = () => toggleChatbot();
    $('btn-close-chatbot').onclick = () => toggleChatbot(false);
    $('chatbot-form').onsubmit = (e) => {
        e.preventDefault();
        const input = $('chatbot-input');
        const val = input.value;
        input.value = '';
        sendChatMessage(val);
    };

    // Initial load
    updateCartUI();
    checkApiHealth();
    loadCategories();
    loadProduits();
    const paymentStatus = new URLSearchParams(window.location.search).get('payment');
    if (paymentStatus) {
        const trackingCode = new URLSearchParams(window.location.search).get('code')
            || localStorage.getItem('boutique_last_order_tracking');
        showToast(
            paymentStatus === 'failed'
                ? "Konnect indique que le paiement n'a pas abouti. Vérifiez le statut de la commande."
                : "Retour de Konnect reçu. Vérification du paiement en cours.",
            paymentStatus === 'failed' ? 'error' : 'info',
        );
        if (trackingCode) {
            $('track-modal').classList.remove('hidden');
            $('track-input').value = trackingCode;
            window.odooApi.getCommande(trackingCode)
                .then((response) => renderTrackedOrder(response.commande))
                .catch((err) => {
                    $('track-result').innerHTML = `<p style="color:#991b1b;">${escapeHtml(err.message)}</p>`;
                });
        }
        window.history.replaceState({}, '', window.location.pathname);
    }
})();