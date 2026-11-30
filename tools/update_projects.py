"""Build the project pool catalogue (projects/projects.yml) from thematicProjects.

All CTM projects live in the repository Erasmus-CTM/thematicProjects, which is also
published as a website (https://erasmus-ctm.github.io/thematicProjects/). Every
project there is a folder with a README.md that holds the metadata as a bullet list:

    # Road planning

    * **Workload:** 4-6 hours
    * **Study programme:** Civil engineering; Land surveying
    * **Prerequisites:** Planar curves; curvature
    * **Languages:** Danish
    * **University:** AAU            (optional, default: the collection)
    * **Authors:** Jane Doe          (optional)
    * **Subject:** Calculus          (optional, default: from the path)
    * **Topic:** Curves              (optional, default: from the path)

Collections (folders):  Calculus/*/*, LinearAlgebra/*/*  (AAU),  DTU/*/*,
NTNU/Projects/*,  UiO/Projects/*,  LU/Projects/*,  RUB/Projects/*.  Each entry of the pool links to the project's
overview page on the thematicProjects website.

Projects from anywhere else can still be listed by hand in projects/projects-extra.yml;
it is appended unchanged.

Run from the folder ctm-website/ (standard library + git):

    python -I tools/update_projects.py                       # from GitHub (main)
    python -I tools/update_projects.py ../thematicProjects   # from a local copy

Then render as usual. Rendering itself never touches the network - the catalogue is
the checked-in projects.yml.
"""
import fnmatch
import json
import pathlib
import re
import subprocess
import sys
import tempfile

ORG = "Erasmus-CTM"
REPO = "thematicProjects"
BRANCH = "main"
SITE = "https://erasmus-ctm.github.io/thematicProjects"

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "projects" / "projects.yml"
EXTRA = ROOT / "projects" / "projects-extra.yml"

# README glob -> (collection label shown in the pool, default university)
COLLECTIONS = [
    ("Calculus/*/*/README.md",      "Thematic projects", "AAU"),
    ("LinearAlgebra/*/*/README.md", "Thematic projects", "AAU"),
    ("DTU/SmallProjects/*/README.md", "Small projects", "DTU"),
    ("DTU/LargeProjects/*/README.md", "Large projects", "DTU"),
    ("NTNU/Projects/*/README.md",   "Matematikk 3A", "NTNU"),
    ("UiO/Projects/*/README.md",    "Linear algebra book", "UiO"),
    ("LU/Projects/*/README.md",     "Python crash course", "LU"),
    ("RUB/Projects/*/README.md",    "Interactive tutorials", "RUB"),
]
SUBJECTS = {"Calculus": "Calculus", "LinearAlgebra": "Linear Algebra"}
LANG_CODES = {"DA": "Danish", "EN": "English", "DE": "German", "NO": "Norwegian", "SV": "Swedish"}


def split_camel(name: str) -> str:
    """'ComplexNumbers' -> 'Complex Numbers', 'PcaWindTurbines' -> 'Pca Wind Turbines'."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)


def q(value: str) -> str:
    """YAML scalar: a JSON string is a valid double-quoted YAML string."""
    return json.dumps(value, ensure_ascii=False)


def parse_readme(text: str) -> dict:
    meta = {}
    m = re.search(r"^#\s+(.+)$", text, re.M)
    if m:
        meta["title"] = m.group(1).strip()
    for key, value in re.findall(r"^\s*[*-]\s*\*\*([^*:]+):?\*\*:?\s*(.+)$", text, re.M):
        meta[key.strip().lower()] = value.strip()
    return meta


class GitSource:
    """Files of a (shallow, not checked out) clone, read with git."""
    def __init__(self, repo: pathlib.Path):
        self.repo = repo

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True,
                              capture_output=True).stdout.decode("utf-8")

    def paths(self) -> list[str]:
        return self.git("-c", "core.quotePath=false", "ls-tree", "-r", "--name-only", "HEAD").splitlines()

    def read(self, path: str) -> str:
        return self.git("show", f"HEAD:{path}")


class DirSource:
    """Files of a local folder (e.g. ../thematicProjects with unpushed changes)."""
    def __init__(self, root: pathlib.Path):
        self.root = root

    def paths(self) -> list[str]:
        skip = ("_site/", ".quarto/", ".git/")
        return [p.relative_to(self.root).as_posix() for p in self.root.rglob("*")
                if p.is_file() and not p.relative_to(self.root).as_posix().startswith(skip)]

    def read(self, path: str) -> str:
        return (self.root / path).read_text(encoding="utf-8")


def main() -> int:
    if len(sys.argv) > 1:
        return build(DirSource(pathlib.Path(sys.argv[1]).resolve()))
    # Shallow clone WITHOUT checkout into a temporary folder; files are read straight
    # from git. (No GitHub API -> no rate limit. No checkout -> works on Windows even
    # with folder names that Windows reserves.)
    with tempfile.TemporaryDirectory() as tmp:
        repo = pathlib.Path(tmp) / REPO
        subprocess.run(["git", "clone", "--quiet", "--depth", "1", "--no-checkout",
                        "--branch", BRANCH, f"https://github.com/{ORG}/{REPO}.git", str(repo)],
                       check=True)
        return build(GitSource(repo))


def build(src) -> int:
    paths = sorted(src.paths())
    items = []
    for pattern, collection, default_uni in COLLECTIONS:
        for readme in [p for p in paths if fnmatch.fnmatch(p, pattern) and p.count("/") == pattern.count("/")]:
            folder = readme.rsplit("/", 1)[0]
            parts = folder.split("/")
            meta = parse_readme(src.read(readme))
            subject = meta.get("subject") or SUBJECTS.get(parts[0], split_camel(parts[0]))
            topic = meta.get("topic") or (split_camel(parts[1]) if parts[0] in SUBJECTS else "")
            # language versions present as task sheets (…DA.qmd, …EN.qmd)
            versions = sorted({m.group(1) for p in paths if p.startswith(folder + "/")
                               for m in [re.search(r"([A-Z]{2})\.qmd$", p)] if m})
            languages = meta.get("languages") or ", ".join(LANG_CODES.get(v, v) for v in versions)
            items.append({
                "title": meta.get("title", split_camel(parts[-1])),
                "path": f"{SITE}/{folder}/",
                "subject": subject,
                "topic": topic,
                "workload": meta.get("workload", ""),
                "programme": meta.get("study programme", ""),
                "prerequisites": meta.get("prerequisites", ""),
                "languages": languages.replace(";", ","),
                "university": meta.get("university", default_uni),
                "authors": meta.get("authors", ""),
                "source": collection,
                "categories": [x for x in (subject, topic) if x],
            })

    lines = [
        "# GENERATED by tools/update_projects.py from github.com/Erasmus-CTM/thematicProjects.",
        "# Do not edit by hand - change the README.md in thematicProjects instead,",
        "# or add projects from other sources to projects-extra.yml.",
    ]
    for it in items:
        lines.append(f"- title: {q(it['title'])}")
        for k in ("path", "subject", "topic", "workload", "programme", "prerequisites",
                  "languages", "university", "authors", "source"):
            lines.append(f"  {k}: {q(it[k])}")
        lines.append("  categories: [" + ", ".join(q(c) for c in it["categories"]) + "]")
    extra = [l for l in EXTRA.read_text(encoding="utf-8").splitlines()
             if l.strip() and not l.lstrip().startswith("#")] if EXTRA.exists() else []
    if extra:
        lines.append("")
        lines.append("# ---- appended from projects-extra.yml ----")
        lines.extend(extra)
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(items)} projects from {REPO} (+ {'extra' if extra else 'no extra'}) -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
