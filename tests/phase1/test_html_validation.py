"""
HTML Validation Tests for Phase 1
Tests validate HTML structure, navigation links, and dynamic markers
"""

import os
import re
import sys
from pathlib import Path

# Set UTF-8 encoding for Windows console
if sys.platform == 'win32':
    import codecs
    sys.stdout = codecs.getwriter('utf-8')(sys.stdout.buffer, 'strict')


def test_html_files_exist():
    """Test that all required HTML files exist"""
    frontend_dir = Path("frontend")
    required_files = [
        "index.html",
        "auth.html", 
        "dashboard.html",
        "game-review.html",
        "analysis-board.html",
        "live-game.html"
    ]
    
    for file in required_files:
        file_path = frontend_dir / file
        assert file_path.exists(), f"Required file {file} does not exist"
        print(f"✓ {file} exists")


def test_html_has_doctype():
    """Test that all HTML files have proper DOCTYPE declaration"""
    frontend_dir = Path("frontend")
    html_files = list(frontend_dir.glob("*.html"))
    
    for html_file in html_files:
        content = html_file.read_text(encoding='utf-8')
        assert "<!DOCTYPE html>" in content, f"{html_file.name} missing DOCTYPE"
        print(f"✓ {html_file.name} has DOCTYPE")


def test_html_has_language_attribute():
    """Test that HTML tags have language attribute"""
    frontend_dir = Path("frontend")
    html_files = list(frontend_dir.glob("*.html"))
    
    for html_file in html_files:
        content = html_file.read_text(encoding='utf-8')
        assert 'lang="en"' in content, f"{html_file.name} missing language attribute"
        print(f"✓ {html_file.name} has language attribute")


def test_no_javascript_in_phase1():
    """Test that pages load only known scripts, and keep inline code to the auth check and page logic"""
    shared = {
        "https://cdn.tailwindcss.com",
        "/tailwind-theme.js",
        "/src/shell.ts",
        "auth-session.js",
        "support.js",
        "/src/main.ts",
    }
    for html_file in Path("frontend").glob("*.html"):
        content = html_file.read_text(encoding='utf-8')
        tags = re.findall(r"<script\b[^>]*>", content)
        sources = [src for tag in tags for src in re.findall(r'\bsrc="([^"]+)"', tag)]
        inline = len(tags) - len(sources)

        for src in sources:
            known = src in shared or re.fullmatch(r"/src/pages/\w+\.ts", src)
            assert known, f"{html_file.name} loads an unexpected script: {src}"
        assert len(sources) == len(set(sources)), f"{html_file.name} loads a script twice"
        assert inline <= 2, f"{html_file.name} has {inline} inline scripts"
        # The shared shell replaced the copied sidebars. Everything else keeps the old limit.
        others = len(tags) - sources.count("/src/shell.ts")
        assert others <= 5, f"{html_file.name} has unexpected JavaScript (found {others} <script> tags)"


def test_data_dynamic_markers():
    """Test that dynamic content areas have data-dynamic markers"""
    frontend_dir = Path("frontend")
    
    # Test auth.html has markers (form inputs)
    auth_content = (frontend_dir / "auth.html").read_text(encoding='utf-8')
    assert 'data-dynamic="true"' in auth_content, "auth.html missing data-dynamic markers"
    
    # Test dashboard.html has markers  
    dashboard_content = (frontend_dir / "dashboard.html").read_text(encoding='utf-8')
    assert 'data-dynamic="true"' in dashboard_content, "dashboard.html missing data-dynamic markers"
    
    print("✓ data-dynamic markers present in required files")


def test_navigation_links():
    """Test that navigation links point to existing files or are planned for future sprints"""
    frontend_dir = Path("frontend")
    existing_files = {f.name for f in frontend_dir.glob("*.html")}
    
    # Files that should exist in Sprint 1 and 2
    sprint1_2_files = {"index.html", "auth.html", "dashboard.html", "game-review.html", "analysis-board.html", "live-game.html"}
    
    # Files planned for future sprints (navigation can reference these)
    future_files = {
        "sparring.html",       # Sprint 3
        "room.html",           # Sprint 3
        "blindfold.html",      # Sprint 3
        "profile.html",        # Sprint 3
        "puzzles.html",        # Sprint 9
        "support.html"         # Support tickets page
    }
    
    # Test dashboard.html navigation
    dashboard_content = (frontend_dir / "dashboard.html").read_text(encoding='utf-8')
    
    # Extract href links
    href_pattern = r'href="([^"]+)"'
    hrefs = re.findall(href_pattern, dashboard_content)
    
    # Check that all .html links either exist or are planned for future
    for href in hrefs:
        if href.endswith('.html'):
            is_sprint1_2 = href in sprint1_2_files
            is_future = href in future_files
            is_external = href.startswith('http') or href.startswith('#')
            
            assert is_sprint1_2 or is_future or is_external, \
                f"Navigation link {href} points to non-existent file and is not planned"
    
    # Test auth.html navigation
    auth_content = (frontend_dir / "auth.html").read_text(encoding='utf-8')
    hrefs_auth = re.findall(href_pattern, auth_content)
    
    for href in hrefs_auth:
        if href.endswith('.html'):
            is_sprint1_2 = href in sprint1_2_files
            is_future = href in future_files
            is_external = href.startswith('http') or href.startswith('#')
            
            assert is_sprint1_2 or is_future or is_external, \
                f"Navigation link {href} points to non-existent file and is not planned"
    
    # Test game-review.html navigation
    game_review_content = (frontend_dir / "game-review.html").read_text(encoding='utf-8')
    hrefs_game_review = re.findall(href_pattern, game_review_content)
    
    for href in hrefs_game_review:
        if href.endswith('.html'):
            is_sprint1_2 = href in sprint1_2_files
            is_future = href in future_files
            is_external = href.startswith('http') or href.startswith('#')
            
            assert is_sprint1_2 or is_future or is_external, \
                f"Navigation link {href} points to non-existent file and is not planned"
    
    # Test analysis-board.html navigation
    analysis_board_content = (frontend_dir / "analysis-board.html").read_text(encoding='utf-8')
    hrefs_analysis_board = re.findall(href_pattern, analysis_board_content)
    
    for href in hrefs_analysis_board:
        if href.endswith('.html'):
            is_sprint1_2 = href in sprint1_2_files
            is_future = href in future_files
            is_external = href.startswith('http') or href.startswith('#')
            
            assert is_sprint1_2 or is_future or is_external, \
                f"Navigation link {href} points to non-existent file and is not planned"
    
    # Test live-game.html navigation
    live_game_content = (frontend_dir / "live-game.html").read_text(encoding='utf-8')
    hrefs_live_game = re.findall(href_pattern, live_game_content)
    
    for href in hrefs_live_game:
        if href.endswith('.html'):
            is_sprint1_2 = href in sprint1_2_files
            is_future = href in future_files
            is_external = href.startswith('http') or href.startswith('#')
            
            assert is_sprint1_2 or is_future or is_external, \
                f"Navigation link {href} points to non-existent file and is not planned"
    
    print("✓ Navigation links point to existing or planned files")


def test_component_documentation():
    """Test that HTML components have documentation comments"""
    frontend_dir = Path("frontend")
    html_files = list(frontend_dir.glob("*.html"))
    
    for html_file in html_files:
        content = html_file.read_text(encoding='utf-8')
        # Check for component documentation format
        has_component_docs = bool(re.search(r'<!--\s*COMPONENT:', content))
        assert has_component_docs, f"{html_file.name} missing component documentation"
        print(f"✓ {html_file.name} has component documentation")


SHELL_PAGES = [
    "dashboard.html", "puzzles.html", "sparring.html", "room.html", "blindfold.html",
    "game-review.html", "analysis-board.html", "profile.html", "live-game.html", "support.html",
]

# Tailwind class name -> design token
THEME_TOKENS = {
    "bg-primary": "bg",
    "bg-secondary": "bg-nav",
    "bg-card": "surface",
    "bg-hover": "surface-raised",
    "border-color": "border",
    "accent-gold": "accent",
    "accent-gold-hover": "accent-hover",
    "text-primary": "text",
    "text-secondary": "text-secondary",
    "text-muted": "text-muted",
    "success": "success",
    "warning": "warning",
    "danger": "danger",
    "engine-blue": "engine",
}


def read_theme(path):
    """Colours in a Tailwind theme file, by class name"""
    content = Path(path).read_text(encoding='utf-8')
    assert "tailwind.config =" in content, f"{path} does not set tailwind.config"
    return dict(re.findall(r"'([a-z-]+)': '(#[0-9A-Fa-f]{6})'", content))


def read_tokens():
    """Colours in tokens.css, by token name"""
    content = Path("frontend/src/styles/tokens.css").read_text(encoding='utf-8')
    return dict(re.findall(r"--([a-z-]+): (#[0-9A-Fa-f]{6});", content))


def contrast(first, second):
    """WCAG contrast ratio of two hex colours"""
    def luminance(colour):
        channels = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    light, dark = sorted((luminance(first), luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def test_tailwind_config_exists():
    """Test that every Tailwind page loads the one shared theme, and none has its own colours"""
    for html_file in Path("frontend").glob("*.html"):
        content = html_file.read_text(encoding='utf-8')
        assert "tailwind.config" not in content, f"{html_file.name} has its own Tailwind colours"
        if "cdn.tailwindcss.com" in content:
            cdn = content.index("cdn.tailwindcss.com")
            theme = content.find('<script src="/tailwind-theme.js"></script>')
            assert theme > cdn, f"{html_file.name} must load /tailwind-theme.js after Tailwind"
    for html_file in Path("admin").glob("*.html"):
        content = html_file.read_text(encoding='utf-8')
        assert "tailwind.config" not in content, f"admin/{html_file.name} has its own Tailwind colours"
        assert '<script src="tailwind-theme.js"></script>' in content, f"admin/{html_file.name} has no theme"


def test_color_palette_consistency():
    """Test that the Tailwind colours are exactly the design tokens, in the app and in admin"""
    theme = read_theme("frontend/public/tailwind-theme.js")
    tokens = read_tokens()
    assert set(theme) == set(THEME_TOKENS)
    for name, token in THEME_TOKENS.items():
        assert theme[name] == tokens[token], f"{name} does not match --{token}"

    admin_theme = read_theme("admin/tailwind-theme.js")
    shared = set(admin_theme) & set(theme)
    assert set(admin_theme) - shared == {"accent-red", "accent-red-hover"}
    for name in shared:
        assert admin_theme[name] == theme[name], f"admin {name} does not match the app"


def test_text_colours_are_readable():
    """Test that text has a contrast of at least 4.5:1 on every surface it is used on"""
    tokens = read_tokens()
    texts = ["text", "text-secondary", "text-muted", "accent", "engine", "success", "warning", "danger"]
    for surface in ("bg", "bg-nav", "surface", "surface-raised"):
        for text in texts:
            ratio = contrast(tokens[text], tokens[surface])
            assert ratio >= 4.5, f"--{text} on --{surface} is only {ratio:.2f}:1"
    for background in ("accent", "accent-hover"):
        assert contrast(tokens["on-accent"], tokens[background]) >= 4.5
    assert contrast(tokens["accent"], tokens["accent-soft"]) >= 4.5


def test_pages_load_shared_styles_and_local_fonts():
    """Test that every page loads the shared styles and none asks Google for fonts"""
    for html_file in Path("frontend").glob("*.html"):
        content = html_file.read_text(encoding='utf-8')
        assert '<link rel="stylesheet" href="/src/styles/app.css">' in content, \
            f"{html_file.name} does not load the shared styles"
        assert "fonts.googleapis.com" not in content, f"{html_file.name} loads Google Fonts"


def test_pages_use_the_shared_shell():
    """Test that signed-in pages use the shared navigation, and that all of its links exist"""
    for name in SHELL_PAGES:
        content = (Path("frontend") / name).read_text(encoding='utf-8')
        assert f'<div id="app-shell" data-page="{name}"></div>' in content, f"{name} has no app shell"
        assert 'src="/src/shell.ts"' in content, f"{name} does not load the app shell"
        assert "<nav" not in content, f"{name} has its own copy of the navigation"
        assert "function logout" not in content, f"{name} has its own log out"

    shell = Path("frontend/src/components/AppShell.ts").read_text(encoding='utf-8')
    linked = set(re.findall(r"href: '([^']+\.html)'", shell))
    assert linked == set(SHELL_PAGES) - {"live-game.html"} | {"index.html"}
    for name in linked:
        assert (Path("frontend") / name).is_file(), f"The app shell links to {name}, which does not exist"


if __name__ == "__main__":
    print("Running Phase 1 HTML Validation Tests...\n")
    
    try:
        test_html_files_exist()
        test_html_has_doctype()
        test_html_has_language_attribute()
        test_no_javascript_in_phase1()
        test_data_dynamic_markers()
        test_navigation_links()
        test_component_documentation()
        test_tailwind_config_exists()
        test_color_palette_consistency()
        test_text_colours_are_readable()
        test_pages_load_shared_styles_and_local_fonts()
        test_pages_use_the_shared_shell()
        
        print("\n✅ All Phase 1 HTML validation tests passed!")
        
    except AssertionError as e:
        print(f"\n[FAIL] Test failed: {e}")
        exit(1)