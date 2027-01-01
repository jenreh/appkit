"""How the pages look that belong to the server, if the app runs alone."""

import reflex as rx

from appkit_apps.site import SiteDesign
from appkit_demo.components.templates import THEME, app_layout, splash_layout
from appkit_demo.components.welcome import app_welcome

DESIGN = SiteDesign(
    template=app_layout,
    public_template=splash_layout,
    # New OAuth users see it until an administrator approves them.
    welcome=app_welcome,
    stylesheets=(
        "https://fonts.googleapis.com/css2?family=Roboto+Flex:wght@400;500;600;700;800&display=swap",
        "css/appkit.css",
        "css/react-zoom.css",
    ),
    style={"font_family": "Roboto Flex", rx.icon: {"stroke_width": "1.5px"}},
    theme=THEME,
)
