"""Scaffold a project for the current problem and open it in VS Code or IntelliJ, where real breakpoints work."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from api import runner, users

TEMPLATES = ["Java", "Spring Boot", "Express"]
APPS = {"VS Code": "Visual Studio Code", "IntelliJ": "IntelliJ IDEA"}
SOURCE_SUFFIXES = {".java", ".js", ".ts", ".properties"}
NAME = re.compile(r"problem-\d+-attempt-\d+-(java|spring-boot|express)")
SKIP_DIRS = {"node_modules", "target", "out", "build", "bin", ".idea", ".vscode"}


def root() -> Path:
    base = Path(os.getenv("WORKSPACES_DIR") or Path(__file__).resolve().parent.parent / "data" / "workspaces")
    return base / f"user-{users.current.get()}" if users.current.get() else base  # ids repeat between accounts, so each gets its own folder


def folder(ctx: dict, template: str) -> Path:
    return root() / f"problem-{ctx['problem_id']}-attempt-{ctx['attempt_id']}-{template.lower().replace(' ', '-')}"


def files_for(template: str, problem: str, code: str) -> dict:
    if template == "Java":
        files = runner.split_files(code)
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
    if sys.platform != "darwin":
        return "Opening an IDE from the app is only supported on macOS."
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
    hint = {"Java": "Write a call in src/Main.java, click in the gutter to set a breakpoint, then Debug.",
            "Spring Boot": "Let the IDE import pom.xml (first time downloads dependencies), then run or debug Application.",
            "Express": "Run `npm install` once in the IDE terminal, then `npm start` or use the 'Debug Express' launch config."}[template]
    return f"Opened in {app}: {d}\n{hint}\nWhen you're done, click 'Pull code back'."


def pull(template: str, code: str, ctx: dict):
    """Returns (editor contents, message). Java brings back the solution file; the others bring back all source files for review."""
    d = folder(ctx, template) if ctx.get("attempt_id") else None
    if not d or not d.exists():
        return code, f"Nothing to pull: open the {template} project first."
    if template == "Java":
        files = sorted(p for p in (d / "src").glob("*.java") if p.name != "Main.java" and runner.HELPERS.get(p.stem) != p.read_text())
    else:
        files = sorted(p for p in d.rglob("*") if p.is_file() and p.suffix in SOURCE_SUFFIXES and not SKIP_DIRS & set(p.relative_to(d).parts))
    files = [p for p in files if not p.is_symlink()]
    if not files:
        return code, f"No source files found in {d}"
    if template == "Java":
        return runner.join_files([(p.name, p.read_text()) for p in files]).rstrip(), f"Pulled {len(files)} file{'s' if len(files) != 1 else ''}"
    text = "\n\n".join(f"// ==== {p.relative_to(d)}\n{p.read_text().rstrip()}" for p in files)
    return text, f"Pulled {len(files)} files"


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
