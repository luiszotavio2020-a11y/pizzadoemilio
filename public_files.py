"""Manifesto dos recursos publicados. Os demais arquivos ficam privados por padrão."""

from contextlib import ExitStack
import os
import stat


FILES = frozenset("""
    index.html cookies.html privacidade.html equipe.html
    bag.js catalog.js menu.js privacy.js shop.js equipe.js menu.json
    style.css privacy.css shop.css equipe.css
    fonts/dm-sans.woff2 fonts/dm-serif-text-italic.woff2 fonts/dm-serif-text.woff2
    fonts/dmsans-license.txt fonts/dmseriftext-license.txt
    img/bacon-3-queijos.webp img/bacon-marguerita.webp img/bacon.webp
    img/calabresa-3-queijos.webp img/calabresa-bacon.webp img/calabresa-com-cheddar.webp
    img/calabresa.webp img/chef.webp img/empty-box.webp img/frango-catupiry.webp
    img/hero.webp img/lombinho-calabresa.webp img/marguerita.webp img/mega-mista.webp
    img/mista.webp img/mussarela-portuguesa.webp img/mussarela.webp
    img/portuguesa-3-queijos.webp img/portuguesa-lombinho.webp
""".split())
TYPES = {
    "html": "text/html; charset=utf-8", "css": "text/css; charset=utf-8",
    "js": "text/javascript; charset=utf-8", "json": "application/json; charset=utf-8",
    "txt": "text/plain; charset=utf-8", "webp": "image/webp", "woff2": "font/woff2",
}


def read_file(root, name):
    # Os nomes autorizados são ASCII canônico. Não decodificar escapes ou resolver "..".
    if name not in FILES:
        raise FileNotFoundError()
    *directories, filename = name.split("/")
    with ExitStack() as stack:
        parent = None
        for directory in [root, *directories]:
            parent = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            stack.callback(os.close, parent)
        fd = os.open(filename, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=parent)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise FileNotFoundError()
            return stream.read()
