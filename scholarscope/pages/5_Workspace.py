"""Compare papers and visualize connections in the research workspace."""

from components.ui import render_sidebar, setup_page
from core.auth import require_login


setup_page("Workspace")
require_login()
render_sidebar()
