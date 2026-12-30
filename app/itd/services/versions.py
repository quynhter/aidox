"""Content identity shared by CLI, web, MCP and future assistants."""
import hashlib

from ..paths import ROOT


def skills_version():
    """Версия определения навыков: SKILL.md, references/*.md и agents/*.yaml.

    База знаний внутри навыка (каталог knowledge/) исключена: она меняется
    отдельно от инструкций и проверяется собственным манифестом.
    """
    digest = hashlib.sha256()
    root = ROOT / 'ai/skills'
    for folder in sorted(path for path in root.iterdir() if path.is_dir() and (path / 'SKILL.md').is_file()):
        files = [folder / 'SKILL.md']
        for pattern in ('references/*.md', 'agents/*.yaml', 'agents/*.yml'):
            files.extend(sorted(folder.glob(pattern)))
        for path in files:
            if path.is_file():
                digest.update(str(path.relative_to(ROOT)).encode() + b'\0')
                digest.update(path.read_bytes() + b'\0')
    return digest.hexdigest()
