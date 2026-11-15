from flask import Flask
from flask_cors import CORS

from config import Config, db

from routes.analytics.overview import overview_bp
from routes.analytics.incidenttrends import incident_trends_bp
from routes.analytics.incidenttypes import incident_types_bp
from routes.analytics.geospatial import geospatial_bp
from routes.analytics.temporal import temporal_bp
from routes.analytics.risk import risk_bp
from routes.analytics.heatmap import heatmap_bp
from routes.analytics.correlation import correlation_bp
from routes.analytics.datasource import datasource_bp
from routes.analytics.gisexport import gisexport_bp
from routes.aiassistant import aiassistant_bp
from routes.mlpipeline import mlpipeline_bp
from routes.intelligence import intelligence_bp
from routes.dashboard import dashboard_bp
from routes.admin import admin_bp
from routes.notifications import notifications_bp
from routes.auth import auth_bp

app = Flask(__name__)

app.config.from_object(Config)

CORS(app)

db.init_app(app)

app.register_blueprint(
    overview_bp,
    url_prefix="/api/analytics"
)
app.register_blueprint(
    incident_trends_bp,
    url_prefix="/api/analytics"
)
app.register_blueprint(
    incident_types_bp,
    url_prefix="/api/analytics"
)
app.register_blueprint(
    geospatial_bp,
    url_prefix="/api/analytics"
)
app.register_blueprint(
    temporal_bp,
    url_prefix="/api/analytics"
)
app.register_blueprint(
    risk_bp,
    url_prefix="/api/analytics"
)
app.register_blueprint(
    heatmap_bp,
    url_prefix="/api/analytics"
)
app.register_blueprint(
    correlation_bp,
    url_prefix="/api/analytics"
)
app.register_blueprint(
    datasource_bp,
    url_prefix="/api/analytics"
)
app.register_blueprint(
    gisexport_bp,
    url_prefix="/api/analytics"
)
app.register_blueprint(
    aiassistant_bp,
    url_prefix="/api"
)
app.register_blueprint(
    mlpipeline_bp,
    url_prefix="/api"
)
app.register_blueprint(
    intelligence_bp,
    url_prefix="/api"
)
app.register_blueprint(
    dashboard_bp,
    url_prefix="/api"
)
app.register_blueprint(
    admin_bp,
    url_prefix="/api"
)
app.register_blueprint(
    notifications_bp,
    url_prefix="/api"
)
app.register_blueprint(
    auth_bp,
    url_prefix="/api"
)

if __name__ == "__main__":
    app.run(
        debug=True,
        port=5000
    )