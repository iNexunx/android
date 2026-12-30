#!/usr/bin/env python3
"""Reapply the iNexunx fork changes on top of a merge with upstream.

Run this after `git merge --no-commit --no-ff <upstream>` while MERGE_HEAD is
present. It resolves conflicts in files the fork knowingly edits, restores
fork-owned files from the pre-merge HEAD, and deterministically reapplies the
small modifications to upstream files.

Unknown merge conflicts are aborted and reported instead of being guessed.
The workflow commits and pushes the staged merge after this script succeeds.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

UPSTREAM_FILES = (
    "FEATURES.md",
    "patches.toml",
    "src/fork/InuHooks.kt",
    "src/fork-app/ApplicationLoaderImpl.kt",
    "src/fork/helpers/update/ApkInstaller.kt",
)

FORK_OWNED_TREES = (
    ".github/workflows",
    ".github/fork",
)

FORK_OWNED_FILES = (
    "src/fork/helpers/SystemPermissions.kt",
    "src/fork/helpers/storage/UploadCache.kt",
    "patches/storage/upload-cache.patch",
)

FORK_FEATURE_IDS = ("FE901", "FE902", "FE903", "FE904")
FORK_PATCH_IDS = ("E901", "E902", "E903")
UPLOAD_CACHE_PATCH = "storage/upload-cache.patch"


def fail(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(1)


def run_git(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", "-C", str(ROOT), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if check and result.returncode != 0:
        fail(f"git {' '.join(args)} failed:\n{result.stderr.strip()}")
    return result


def git_out(*args: str) -> str:
    return run_git(*args).stdout


def git_show(commit: str, path: str) -> str:
    return git_out("show", f"{commit}:{path}")


def git_ls_tree(commit: str, path: str) -> list[str]:
    out = git_out("ls-tree", "-r", "--name-only", commit, "--", path).strip()
    return out.splitlines() if out else []


def git_ls_files(path: str) -> list[str]:
    out = git_out("ls-files", "--", path).strip()
    return out.splitlines() if out else []


def read_text(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def write_text(path: str, text: str) -> None:
    target = ROOT / path
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def require(condition: bool, message: str) -> None:
    if not condition:
        fail(message)


def extract_rows(text: str, ids: tuple[str, ...]) -> list[str]:
    rows: dict[str, str] = {}
    for line in text.splitlines():
        match = re.match(r"^\|\s*([A-Z]+\d+)\s*\|", line)
        if match and match.group(1) in ids:
            key = match.group(1)
            require(key not in rows, f"duplicate {key} row in fork FEATURES.md")
            rows[key] = line
    missing = [key for key in ids if key not in rows]
    require(not missing, f"fork FEATURES.md is missing rows: {', '.join(missing)}")
    return [rows[key] for key in ids]


def extract_manifest_block(text: str) -> str:
    header = f'[patches."{UPLOAD_CACHE_PATCH}"]'
    lines = text.splitlines(keepends=True)
    starts = [index for index, line in enumerate(lines) if line.rstrip("\r\n") == header]
    require(
        len(starts) == 1,
        f"expected exactly one {header} section in fork patches.toml, found {len(starts)}",
    )
    start = starts[0]
    end = start + 1
    while end < len(lines) and not lines[end].startswith("["):
        end += 1
    block = "".join(lines[start:end]).strip() + "\n"
    for field in ("author =", "date =", "message ="):
        require(field in block, f"{header} section in fork patches.toml lacks {field}")
    return block


def reset_tree_to_commit(commit: str, path: str) -> None:
    ours = set(git_ls_tree(commit, path))
    current = set(git_ls_files(path))
    for extra in sorted(current - ours):
        run_git("rm", "-f", "--ignore-unmatch", "--", extra)
    if ours:
        run_git("checkout", commit, "--", path)


def ensure_import(text: str, import_line: str, preferred_before: tuple[str, ...]) -> str:
    if re.search(rf"^{re.escape(import_line)}$", text, re.MULTILINE):
        return text
    for anchor in preferred_before:
        match = re.search(rf"^{re.escape(anchor)}$", text, re.MULTILINE)
        if match:
            return text[: match.start()] + import_line + "\n" + text[match.start() :]
    imports = list(re.finditer(r"^import .*$", text, re.MULTILINE))
    require(bool(imports), f"cannot find an import block to add {import_line}")
    position = imports[-1].end()
    return text[:position] + "\n" + import_line + text[position:]


def remove_import_if_unused(text: str, import_line: str, symbol: str) -> str:
    line = import_line + "\n"
    if line not in text:
        return text
    candidate = text.replace(line, "", 1)
    body = re.sub(r"^import .*$", "", candidate, flags=re.MULTILINE)
    if re.search(rf"\b{re.escape(symbol)}\b", body):
        return text
    return candidate


def apply_features(text: str, feature_rows: list[str], patch_rows: list[str]) -> str:
    for row_id in (*FORK_FEATURE_IDS, *FORK_PATCH_IDS):
        require(
            re.search(rf"^\|\s*{row_id}\s*\|", text, re.MULTILINE) is None,
            f"upstream FEATURES.md already uses fork-reserved id {row_id}",
        )
    require(
        re.search(r"^### fork additions\s*$", text, re.MULTILINE) is None,
        "upstream FEATURES.md already has a '### fork additions' section",
    )
    base_heading = re.search(r"^## inugram base\s*$", text, re.MULTILINE)
    require(base_heading is not None, "FEATURES.md has no '## inugram base' heading")
    block = (
        "### fork additions\n\n"
        "| id | feature | status | details |\n"
        "| --- | --- | --- | --- |\n"
        + "\n".join(feature_rows)
        + "\n\n"
    )
    text = text[: base_heading.start()] + block + text[base_heading.start() :]

    patch_heading = re.search(
        r"^### patches: inugram(?: \([^)]*\))?\s*$", text, re.MULTILINE
    )
    require(
        patch_heading is not None,
        "FEATURES.md has no '### patches: inugram' heading",
    )
    block = "\n".join(patch_rows) + "\n\n"
    return text[: patch_heading.start()] + block + text[patch_heading.start() :]


def apply_manifest(text: str, block: str) -> str:
    header = f'[patches."{UPLOAD_CACHE_PATCH}"]'
    require(
        re.search(rf"^{re.escape(header)}$", text, re.MULTILINE) is None,
        f"upstream patches.toml already contains {header}",
    )
    return text.rstrip("\r\n") + "\n\n" + block.strip() + "\n"


def apply_inu_hooks(text: str) -> str:
    text = ensure_import(
        text,
        "import desu.inugram.helpers.SystemPermissions",
        ("import desu.inugram.helpers.UrlCleanerHelper",),
    )
    signature = "    fun onResume(launchActivity: LaunchActivity) {\n"
    start = text.find(signature)
    require(start >= 0, "InuHooks.kt has no onResume(LaunchActivity) function")
    require(
        text.find(signature, start + 1) < 0,
        "InuHooks.kt has multiple onResume(LaunchActivity) functions",
    )
    body_start = start + len(signature)
    closing = re.search(r"^    \}\n", text[body_start:], re.MULTILINE)
    require(closing is not None, "InuHooks.kt onResume has no closing brace")
    body = text[body_start : body_start + closing.start()]
    require(
        "SystemPermissions.onResume(launchActivity)" not in body,
        "InuHooks.kt onResume already calls SystemPermissions.onResume",
    )
    insert_at = body_start + closing.start()
    call = "        SystemPermissions.onResume(launchActivity)\n"
    return text[:insert_at] + call + text[insert_at:]


def apply_application_loader(text: str) -> str:
    text = ensure_import(
        text,
        "import desu.inugram.helpers.SystemPermissions",
        ("import desu.inugram.helpers.update.ApkInstaller",),
    )
    method_pattern = re.compile(
        r"(?ms)^    override fun checkApkInstallPermissions\(context: Context\): Boolean \{\r?\n.*?^    \}\r?\n"
    )
    matches = list(method_pattern.finditer(text))
    require(
        len(matches) == 1,
        f"expected one checkApkInstallPermissions method in ApplicationLoaderImpl.kt, found {len(matches)}",
    )
    method = (
        "    override fun checkApkInstallPermissions(context: Context): Boolean {\n"
        "        if (SystemPermissions.canInstallPackages(context)) return true\n"
        "        SystemPermissions.openUnknownSourcesSettings(context)\n"
        "        return false\n"
        "    }\n"
    )
    text = text[: matches[0].start()] + method + text[matches[0].end() :]
    text = remove_import_if_unused(
        text, "import org.telegram.messenger.ApplicationLoader", "ApplicationLoader"
    )
    return remove_import_if_unused(
        text, "import org.telegram.ui.Components.AlertsCreator", "AlertsCreator"
    )


def apply_apk_installer(text: str) -> str:
    text = ensure_import(
        text,
        "import desu.inugram.helpers.SystemPermissions",
        ("import org.telegram.messenger.AndroidUtilities",),
    )
    old = (
        "        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && !activity.packageManager.canRequestPackageInstalls()) {\n"
        "            AlertsCreator.createApkRestrictedDialog(activity, null).show()\n"
        "            return\n"
        "        }"
    )
    new = (
        "        if (!SystemPermissions.canInstallPackages(activity)) {\n"
        "            SystemPermissions.openUnknownSourcesSettings(activity)\n"
        "            return\n"
        "        }"
    )
    require(
        text.count(old) == 1,
        "ApkInstaller.kt does not contain the expected restricted-install dialog block",
    )
    return text.replace(old, new, 1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--upstream", required=True)
    parser.add_argument("--fork", required=True)
    args = parser.parse_args()

    fork_head = git_out("rev-parse", "--verify", args.fork).strip()
    upstream = git_out("rev-parse", "--verify", args.upstream).strip()
    current_head = git_out("rev-parse", "--verify", "HEAD").strip()
    merge_head_result = run_git("rev-parse", "--verify", "MERGE_HEAD", check=False)
    require(
        merge_head_result.returncode == 0,
        "no merge is in progress (MERGE_HEAD is missing)",
    )
    merge_head = merge_head_result.stdout.strip()
    require(
        current_head == fork_head,
        f"HEAD moved during merge: expected {fork_head}, got {current_head}",
    )
    require(
        merge_head == upstream,
        f"MERGE_HEAD is {merge_head}, expected upstream {upstream}",
    )

    fork_features = git_show(fork_head, "FEATURES.md")
    fork_manifest = git_show(fork_head, "patches.toml")
    feature_rows = extract_rows(fork_features, FORK_FEATURE_IDS)
    patch_rows = extract_rows(fork_features, FORK_PATCH_IDS)
    manifest_block = extract_manifest_block(fork_manifest)

    for path in FORK_OWNED_FILES:
        result = run_git("cat-file", "-e", f"{fork_head}:{path}", check=False)
        require(result.returncode == 0, f"fork HEAD is missing {path}")

    unmerged = git_out("diff", "--name-only", "--diff-filter=U").strip().splitlines()
    unknown = [
        path
        for path in unmerged
        if path not in UPSTREAM_FILES
        and path not in FORK_OWNED_FILES
        and path not in (".github/workflows", ".github/fork")
        and not path.startswith(".github/workflows/")
        and not path.startswith(".github/fork/")
    ]
    if unknown:
        run_git("merge", "--abort", check=False)
        fail("unexpected upstream conflicts:\n  " + "\n  ".join(unknown))

    # Start from upstream's copies of the files the fork edits, then reapply.
    run_git("checkout", upstream, "--", *UPSTREAM_FILES)

    # Keep fork-only files and workflows exactly as they were on fork HEAD.
    for tree in FORK_OWNED_TREES:
        reset_tree_to_commit(fork_head, tree)
    run_git("checkout", fork_head, "--", *FORK_OWNED_FILES)

    remaining = git_out("diff", "--name-only", "--diff-filter=U").strip()
    require(not remaining, f"unresolved merge conflicts remain:\n{remaining}")

    write_text("FEATURES.md", apply_features(read_text("FEATURES.md"), feature_rows, patch_rows))
    write_text("patches.toml", apply_manifest(read_text("patches.toml"), manifest_block))
    write_text("src/fork/InuHooks.kt", apply_inu_hooks(read_text("src/fork/InuHooks.kt")))
    write_text(
        "src/fork-app/ApplicationLoaderImpl.kt",
        apply_application_loader(read_text("src/fork-app/ApplicationLoaderImpl.kt")),
    )
    write_text(
        "src/fork/helpers/update/ApkInstaller.kt",
        apply_apk_installer(read_text("src/fork/helpers/update/ApkInstaller.kt")),
    )

    permissions = read_text("src/fork/helpers/SystemPermissions.kt")
    require(
        "DIRECT_PERMISSION_SETUP" not in permissions
        and "InuConfig" not in permissions,
        "SystemPermissions.kt should run without the removed DIRECT_PERMISSION_SETUP flag",
    )
    require(
        "UploadCache.copyToCache" in read_text("patches/storage/upload-cache.patch"),
        "upload-cache.patch does not contain the UploadCache.copyToCache hook",
    )

    run_git("add", "--", *UPSTREAM_FILES)
    workflow_changes = git_out(
        "diff", "--cached", "--name-only", fork_head, "--", ".github/workflows"
    ).strip()
    require(
        not workflow_changes,
        "sync unexpectedly modifies workflow files:\n" + workflow_changes,
    )
    print("Reapplied fork changes on top of upstream merge.")


if __name__ == "__main__":
    main()
