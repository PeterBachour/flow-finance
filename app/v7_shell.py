from pathlib import Path
from string import Template

from fastapi.responses import HTMLResponse

from .version import VERSION

SHELL = Template(Path(__file__).with_name('v7.html').read_text(encoding='utf-8'))


def render_home(*, lab: bool):
    return HTMLResponse(SHELL.substitute(
        lab='true' if lab else 'false',
        title='Flow V7 · Lab' if lab else 'Flow Finance',
        notice='Laboratoire sur copie indépendante. Aucun déploiement.' if lab else f'Flow Finance · {VERSION}',
        manifest='/v7/manifest.webmanifest' if lab else '/manifest.webmanifest',
        legacy='/' if lab else '/legacy/',
        target='Copie locale uniquement.' if lab else 'Import dans la base active.',
        revision='' if lab else f'?v={VERSION}',
    ))
