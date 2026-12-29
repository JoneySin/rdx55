"""HTTP composition root. Route modules do not own an application."""
from aiohttp import web
from web.access import admin_access, telegram_media
from web.admin_routes import register_admin_components
from web.brand_routes import brand_routes
from web.search_api import search_routes
from web.stream_routes import routes
from web.web_assets import install_assets


def create_app() -> web.Application:
    app = web.Application(middlewares=[admin_access], client_max_size=100 * 1024**2)
    install_assets(app)
    app.router.add_post('/api/telegram-media', telegram_media)
    for resource in (routes, brand_routes, search_routes):
        app.add_routes(resource)
    register_admin_components(app)
    return app


web_app = create_app()
