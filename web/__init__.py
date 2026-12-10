from flask import Flask, render_template

from config import Config
from web import assets
from web.extensions import compress, db, migrate


def create_app(config_class=Config):
    app = Flask(
        __name__,
        template_folder='../templates',
        static_folder='../static',
    )
    app.config.from_object(config_class)

    # Extensions
    db.init_app(app)
    migrate.init_app(app, db)
    compress.init_app(app)
    assets.init_app(app)

    # Keep a SQLite database across restarts where the disk doesn't last
    from web import db_backup
    db_backup.init_app(app, db)

    # Import models so Alembic discovers them
    import web.models  # noqa: F401

    # Blueprints
    from web.routes.main import main_bp
    from web.routes.scouting import scouting_bp
    from web.routes.teams import teams_bp
    from web.routes.matches import matches_bp
    from web.routes.admin import admin_bp
    from web.routes.analytics import analytics_bp
    from web.routes.oauth import oauth_bp
    from web.routes.mcp import mcp_bp
    app.register_blueprint(main_bp)
    app.register_blueprint(scouting_bp)
    app.register_blueprint(teams_bp)
    app.register_blueprint(matches_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(analytics_bp)
    app.register_blueprint(oauth_bp)
    app.register_blueprint(mcp_bp)

    # Current home team / league in every template
    from web.utils.current_team import lucky_bot, scout_stars, template_context
    app.context_processor(template_context)
    app.jinja_env.globals.update(lucky_bot=lucky_bot, scout_stars=scout_stars)

    # Template filters
    from web.utils.markdown import render_markdown
    app.add_template_filter(render_markdown, 'markdown')

    # CLI commands
    from web.commands import seed_command, import_matches_command, seed_demo_command
    app.cli.add_command(seed_command)
    app.cli.add_command(import_matches_command)
    app.cli.add_command(seed_demo_command)

    # Error handlers
    from web.games import GameNotSetUp

    @app.errorhandler(GameNotSetUp)
    def game_not_set_up(e):
        return render_template('errors/game_not_set_up.html', game=e.game), 503

    @app.errorhandler(404)
    def not_found(e):
        return render_template('errors/404.html'), 404

    @app.errorhandler(500)
    def server_error(e):
        return render_template('errors/500.html'), 500

    return app
