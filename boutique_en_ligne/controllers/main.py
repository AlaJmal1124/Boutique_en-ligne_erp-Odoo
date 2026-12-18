# -*- coding: utf-8 -*-
import os
from odoo import http
from odoo.http import request
from odoo.http.session import logout


class BoutiqueAuthController(http.Controller):
    @http.route('/boutique/start', type='http', auth='none', methods=['GET'], sitemap=False)
    def boutique_start(self, **kw):
        """Force une nouvelle authentification avant l'accès au back-office."""
        logout(request.session, keep_db=True)
        return request.redirect('/web/login?redirect=/boutique/authorize', 303)

    @http.route('/boutique/authorize', type='http', auth='user', methods=['GET'], sitemap=False)
    def boutique_authorize(self, **kw):
        """Réserve l'accès au back-office aux administrateurs Odoo."""
        if not request.env.user.has_group('base.group_system'):
            return request.make_response(
                'Accès réservé aux administrateurs.',
                headers=[('Content-Type', 'text/plain; charset=utf-8')],
                status=403,
            )
        return request.redirect('/web', 303)

    @http.route('/boutique', type='http', auth='none', sitemap=False)
    def boutique_storefront(self, **kw):
        """Sert l'application web moderne connectée aux API Odoo."""
        html_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            'static', 'web_app', 'index.html'
        )
        with open(html_path, 'r', encoding='utf-8') as f:
            content = f.read()
        content = content.replace(
            '<head>',
            '<head>\n    <base href="/boutique_en_ligne/static/web_app/"/>',
            1,
        )
        return request.make_response(
            content,
            headers=[('Content-Type', 'text/html; charset=utf-8')]
        )
