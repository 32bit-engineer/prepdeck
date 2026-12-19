"""Scaffold a project for the current problem and open it in VS Code or IntelliJ, where real breakpoints work.

On the user's own Mac the app opens the IDE itself. On a server (Linux, a container, any machine that is not the user's own) it cannot reach the
user's screen, so the project goes to the browser as a zip, and the user's changes come back as a zip."""

import io
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from api import runner, users

TEMPLATES = ["Java", "Spring Boot", "Express"]
APPS = {"VS Code": "Visual Studio Code", "IntelliJ": "IntelliJ IDEA"}
SOURCE_SUFFIXES = {".java", ".js", ".ts", ".properties"}
NAME = re.compile(r"problem-\d+-attempt-\d+-(java|spring-boot|express)")
SKIP_DIRS = {"node_modules", "target", "out", "build", "bin", ".idea", ".vscode"}
HINTS = {"Java": "Write a call in src/Main.java, click in the gutter to set a breakpoint, then Debug.",
         "Spring Boot": "Let the IDE import pom.xml (first time downloads dependencies), then run or debug Application.",
         "Express": "Run `npm install` once in the IDE terminal, then `npm start` or use the 'Debug Express' launch config."}
ZIP_NAME = re.compile(r"problem-\d+-attempt-\d+-(java|spring-boot|express)\.zip")
MAX_UPLOAD = 2 * 1024 * 1024  # all the source of a practice project is far below this; a bigger zip is not one
MAX_ENTRIES = 500
ZIP_KEEP = 24 * 3600


def local() -> bool:
    """True when the app runs on the user's own Mac, so `open -a` opens the IDE on the screen they are looking at. Set REMOTE_IDE=1 to force the zip way."""
    return sys.platform == "darwin" and not os.getenv("REMOTE_IDE")


def root() -> Path:
    base = Path(os.getenv("WORKSPACES_DIR") or Path(__file__).resolve().parent.parent / "data" / "workspaces")
    return base / f"user-{users.current.get()}" if users.current.get() else base  # ids repeat between accounts, so each gets its own folder


def folder(ctx: dict, template: str) -> Path:
    return root() / f"problem-{ctx['problem_id']}-attempt-{ctx['attempt_id']}-{template.lower().replace(' ', '-')}"


def files_for(template: str, problem: str, code: str) -> dict:
    if template == "Java":
        files = [(n, t) for n, t in runner.split_files(code) if n.endswith(".java")]
        return {
            "PROBLEM.md": problem,
            **{f"src/{helper}": text for helper, text in runner.helpers_for(code).items()},
            **{f"src/{name}": (text if re.search(r"^\s*import\s+java\.util\.\*", text, re.M) else "import java.util.*;\n" + text) + "\n" for name, text in files},
            "src/Main.java": "import java.util.*;\n\npublic class Main {\n    public static void main(String[] args) {\n        // call your code here, set a breakpoint, press Debug\n    }\n}\n",
            ".vscode/settings.json": '{ "java.project.sourcePaths": ["src"] }\n',
        }
    if template == "Spring Boot":
        return {
            "PROBLEM.md": problem,
            "pom.xml": """<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <modelVersion>4.0.0</modelVersion>
  <parent>
    <groupId>org.springframework.boot</groupId>
    <artifactId>spring-boot-starter-parent</artifactId>
    <version>3.5.0</version>
    <relativePath/>
  </parent>
  <groupId>practice</groupId>
  <artifactId>lld</artifactId>
  <version>0.0.1</version>
  <properties><java.version>21</java.version></properties>
  <dependencies>
    <dependency><groupId>org.springframework.boot</groupId><artifactId>spring-boot-starter-web</artifactId></dependency>
    <dependency><groupId>org.springframework.boot</groupId><artifactId>spring-boot-starter-test</artifactId><scope>test</scope></dependency>
  </dependencies>
  <build><plugins><plugin><groupId>org.springframework.boot</groupId><artifactId>spring-boot-maven-plugin</artifactId></plugin></plugins></build>
</project>
""",
            "src/main/java/practice/Application.java": """package practice;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

@SpringBootApplication
public class Application {
    public static void main(String[] args) {
        SpringApplication.run(Application.class, args);
    }
}
""",
            "src/main/java/practice/HealthController.java": """package practice;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class HealthController {
    @GetMapping("/health")
    public String health() {
        return "ok";
    }
}
""",
            "src/main/resources/application.properties": "server.port=8080\n",
        }
    if template == "Express":
        return {
            "PROBLEM.md": problem,
            "package.json": """{
  "name": "lld-practice",
  "private": true,
  "scripts": { "start": "node --watch src/index.js" },
  "dependencies": { "express": "^5.0.0" }
}
""",
            "src/index.js": """const express = require("express");

const app = express();
app.use(express.json());

app.get("/health", (req, res) => res.send("ok"));

app.listen(3000, () => console.log("http://localhost:3000"));
""",
            ".vscode/launch.json": """{
  "version": "0.2.0",
  "configurations": [
    { "type": "node", "request": "launch", "name": "Debug Express", "program": "${workspaceFolder}/src/index.js" }
  ]
}
""",
        }
    raise ValueError(template)


def open_in(app: str, template: str, problem: str, code: str, ctx: dict) -> str:
    reason = runner.unavailable()
    if reason and "JDK" not in reason:
        return reason
    if not local():
        return "This app is running on a server, so it cannot open an IDE on your computer. Use 'Download project' instead."
    if not ctx.get("attempt_id"):
        return "Start an interview first."
    d = folder(ctx, template)
    for rel, content in files_for(template, problem, code).items():
        path = d / rel
        if not path.exists():  # reopening must never overwrite work done in the IDE
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
    result = subprocess.run(["open", "-a", APPS[app], str(d)], capture_output=True, text=True)
    if result.returncode != 0:
        return f"Could not open {app}: {result.stderr.strip()}\nThe project is at {d}"
    hint = HINTS[template]
    return f"Opened in {app}: {d}\n{hint}\nWhen you're done, click 'Pull code back'."


def _wanted(rel: str) -> bool:
    parts = Path(rel).parts
    return Path(rel).suffix in SOURCE_SUFFIXES and not SKIP_DIRS & set(parts) and ".." not in parts and not Path(rel).is_absolute()


def _brought_back(template: str, files: dict, code: str, where: str):
    """Returns (editor contents, message). Java brings back the solution files; the others bring back all source files for review. files: {path: text}."""
    if template == "Java":
        picked = sorted((n, t) for n, t in files.items() if n.startswith("src/") and "/" not in n[4:] and Path(n).suffix == ".java"
                        and Path(n).name != "Main.java" and runner.HELPERS.get(Path(n).stem) != t)
    else:
        picked = sorted((n, t) for n, t in files.items() if _wanted(n))
    if not picked:
        return code, f"No source files found in {where}"
    if template == "Java":
        return runner.join_files([(Path(n).name, t) for n, t in picked]).rstrip(), f"Pulled {len(picked)} file{'s' if len(picked) != 1 else ''}"
    return "\n\n".join(f"// ==== {n}\n{t.rstrip()}" for n, t in picked), f"Pulled {len(picked)} files"


def pull(template: str, code: str, ctx: dict):
    d = folder(ctx, template) if ctx.get("attempt_id") else None
    if not d or not d.exists():
        return code, f"Nothing to pull: open the {template} project first."
    files = {str(p.relative_to(d)): p.read_text(errors="replace") for p in d.rglob("*") if p.is_file() and not p.is_symlink() and _wanted(str(p.relative_to(d)))}
    return _brought_back(template, files, code, str(d))


# ---------------------------------------------------------------- a server: the project goes to the browser as a zip, and comes back as one

def zips() -> Path:
    return root() / "_zips"


def download(template: str, problem: str, code: str, ctx: dict):
    """Returns (message, url of the zip). The zip is the same project the IDE would have opened, with a note on how to open it."""
    if not ctx.get("attempt_id"):
        return "Start an interview first.", ""
    name = folder(ctx, template).name
    files = files_for(template, problem, code)
    files["README.txt"] = ("Open this folder in your IDE:\n  VS Code:   code .   (or File > Open Folder)\n  IntelliJ:  File > Open, pick the folder (pom.xml / build file projects import by themselves)\n\n"
                           + HINTS[template] + "\n\nWhen you are done, zip the folder and use 'Upload it back' in the IDE tab. Only your source files are read.\n")
    out = zips()
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.zip"):  # a download is only needed for a moment
        if time.time() - old.stat().st_mtime > ZIP_KEEP:
            old.unlink(missing_ok=True)
    with zipfile.ZipFile(out / f"{name}.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for rel, text in files.items():
            z.writestr(f"{name}/{rel}", text)
    return (f"The project is downloading as {name}.zip. Unzip it and open the folder in VS Code or IntelliJ (README.txt inside says how).\n"
            f"{HINTS[template]}\nWhen you're done, zip the folder and click 'Upload it back'."), f"/workspace/download/{name}.zip"


def pull_zip(upload, template: str, code: str, ctx: dict):
    """The folder the user worked on, zipped and uploaded: read in memory (nothing is unpacked to disk), and only source files are taken."""
    path = getattr(upload, "name", upload)
    if not path:
        return code, "Choose the zip of your project folder."
    try:
        with zipfile.ZipFile(path) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            if len(infos) > MAX_ENTRIES or sum(i.file_size for i in infos) > MAX_UPLOAD * 20:
                return code, "That zip is too large to be a practice project."
            names = [i.filename.replace("\\", "/") for i in infos]
            top = {n.split("/", 1)[0] for n in names}
            strip = len(top) == 1 and all("/" in n for n in names)  # the folder itself was zipped: look inside it
            files = {}
            for i, n in zip(infos, names):
                rel = n.split("/", 1)[1] if strip else n
                if _wanted(rel) and i.file_size <= MAX_UPLOAD:
                    files[rel] = z.open(i).read(MAX_UPLOAD + 1).decode(errors="replace")
    except (zipfile.BadZipFile, OSError):
        return code, "That is not a zip file. Zip the project folder and try again."
    return _brought_back(template, files, code, "the zip")


def download_route(request) -> Response:
    name = request.path_params["name"]
    path = zips() / name
    if not ZIP_NAME.fullmatch(name) or not users.current.get() or not path.is_file():  # only this user's own folder is ever read, and only names the app made
        return JSONResponse({"error": "That download is not available."}, 404)
    return Response(path.read_bytes(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


routes = [Route("/workspace/download/{name}", download_route, methods=["GET"])]


def list_workspaces() -> list:
    if not root().is_dir():
        return []
    found = []
    for d in root().iterdir():
        if NAME.fullmatch(d.name) and d.is_dir() and not d.is_symlink():
            size = 0
            for base, _, names in os.walk(d):  # does not follow symlinks
                size += sum(os.lstat(os.path.join(base, n)).st_size for n in names)
            found.append({"name": d.name, "size": size, "modified": d.stat().st_mtime})
    return sorted(found, key=lambda w: w["modified"], reverse=True)


def delete_workspaces(names: list) -> list:
    """Permanently delete the named workspaces. Only names that list_workspaces() reports are touched."""
    known = {w["name"] for w in list_workspaces()}
    deleted = [n for n in names if n in known]
    for n in deleted:
        shutil.rmtree(root() / n)
    return deleted
