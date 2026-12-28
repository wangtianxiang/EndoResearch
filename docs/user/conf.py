project = "EndoResearch"
author = "EndoResearch"
language = "zh_CN"
extensions = ["sphinx.ext.githubpages"]
html_theme = "pydata_sphinx_theme"
html_title = "EndoResearch 使用手册"
html_static_path = ["_static"]
html_extra_path = ["_verification"]
html_css_files = ["manual.css"]
html_copy_source = False
html_show_sourcelink = False
html_use_index = False
html_search_language = "zh"
html_theme_options = {
    "logo": {"text": "EndoResearch"},
    "github_url": "https://github.com/wangtianxiang/EndoResearch",
    "show_nav_level": 1,
    "navigation_with_keys": True,
    "header_links_before_dropdown": 6,
    "navbar_align": "left",
    "footer_start": ["copyright"],
    "footer_end": ["sphinx-version", "theme-version"],
}
copyright = "EndoResearch"
