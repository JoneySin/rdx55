from aiohttp import web
from web.login_routes import login_routes
from web.dashboard_routes import dashboard_routes
from web.stats_routes import stats_routes
from web.profile_routes import profile_routes
from web.actor_routes import actor_routes
from web.post_routes import post_routes
from web.recycle_routes import recycle_routes
from web.playlist_routes import playlist_routes

ADMIN_COMPONENTS = (
    login_routes, dashboard_routes, stats_routes, profile_routes,
    actor_routes, post_routes, recycle_routes, playlist_routes,
)


def register_admin_components(app: web.Application):
    for component in ADMIN_COMPONENTS:
        app.add_routes(component)
