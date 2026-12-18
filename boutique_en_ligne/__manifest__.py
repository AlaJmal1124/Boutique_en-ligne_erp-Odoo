# -*- coding: utf-8 -*-
{
    'name': 'Boutique en ligne',
    'version': '1.0.0',
    'category': 'Sales',
    'summary': "Gestion d'une boutique en ligne : catalogue, paniers, commandes et paiements",
    'author': 'Ala - ESC Sfax',
    'license': 'LGPL-3',
    'depends': ['base', 'web'],
    'data': [
        'security/ir.access.csv',
        'data/sequence_data.xml',
        'data/cron_data.xml',
        'report/commande_report.xml',
        'report/commande_template.xml',
        'views/produit_views.xml',
        'views/client_views.xml',
        'views/commande_views.xml',
        'views/payment_settings_views.xml',
        'views/menus.xml',
        'views/login_templates.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'boutique_en_ligne/static/src/chatbot/boutique_chatbot_systray.js',
            'boutique_en_ligne/static/src/chatbot/boutique_chatbot_systray.xml',
            'boutique_en_ligne/static/src/chatbot/boutique_chatbot_systray.scss',
        ],
    },
    'demo': ['demo/demo_data.xml'],
    'application': True,
    'installable': True,
    'auto_install': False,
}
