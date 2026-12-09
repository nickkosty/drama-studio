# Releasing a new version

Members get updates by restarting their app. Their setup command has `--refresh-package drama-studio`, so each restart
pulls the newest commit on `main`. Anyone on an older version also sees an "update available" note in start_here.

## Steps

1. **Make your change.**
2. **Bump the version** in both places (same number, e.g. 0.4.1 -> 0.4.2):
   - `pyproject.toml` (`version = "..."`)
   - `src/drama_studio/__init__.py` (`__version__ = "..."`)
3. **Add a CHANGELOG entry** at the top of `CHANGELOG.md` (`## 0.4.2` and a few short bullets in plain words), then
   copy it into the package so members see it as "What's new":
   ```bash
   cp CHANGELOG.md src/drama_studio/content/CHANGELOG.md
   ```
4. **Run the 14 tests** (all must say PASS):
   ```bash
   env -u VIRTUAL_ENV -u PYTHONPATH /Users/nickkosty/.hermes/bin/uv run python tests/stdio_test.py
   env -u VIRTUAL_ENV -u PYTHONPATH /Users/nickkosty/.hermes/bin/uv run python tests/e2e_test.py
   env -u VIRTUAL_ENV -u PYTHONPATH /Users/nickkosty/.hermes/bin/uv run python tests/research_test.py
   env -u VIRTUAL_ENV -u PYTHONPATH /Users/nickkosty/.hermes/bin/uv run python tests/regressions_083_test.py
   env -u VIRTUAL_ENV -u PYTHONPATH /Users/nickkosty/.hermes/bin/uv run python tests/regressions_084_test.py
   env -u VIRTUAL_ENV -u PYTHONPATH /Users/nickkosty/.hermes/bin/uv run python tests/regressions_090_music_test.py
   env -u VIRTUAL_ENV -u PYTHONPATH /Users/nickkosty/.hermes/bin/uv run python tests/regressions_090_agnostic_test.py
   env -u VIRTUAL_ENV -u PYTHONPATH /Users/nickkosty/.hermes/bin/uv run python tests/regressions_090_faces_test.py
   env -u VIRTUAL_ENV -u PYTHONPATH /Users/nickkosty/.hermes/bin/uv run python tests/regressions_091_wanphone_test.py
   env -u VIRTUAL_ENV -u PYTHONPATH /Users/nickkosty/.hermes/bin/uv run python tests/regressions_091_captions_test.py
   env -u VIRTUAL_ENV -u PYTHONPATH /Users/nickkosty/.hermes/bin/uv run python tests/regressions_091_preflight_test.py
   env -u VIRTUAL_ENV -u PYTHONPATH /Users/nickkosty/.hermes/bin/uv run python tests/regressions_091_vo_test.py
   env -u VIRTUAL_ENV -u PYTHONPATH /Users/nickkosty/.hermes/bin/uv run python tests/regressions_dec8_lessons_test.py, regressions_nightly_1208_test.py, regressions_093_kie_dns_test.py
   env -u VIRTUAL_ENV -u PYTHONPATH /Users/nickkosty/.hermes/bin/uv run python tests/regressions_095_course_test.py
   ```
   The stdio test fails if the two version numbers or the two CHANGELOG copies don't match.
5. **Commit and push** to `main`:
   ```bash
   git add -A && git commit -m "v0.4.2: what changed" && git push origin main
   ```
6. **Done.** Members get it the next time they restart their app. Within 6 hours, anyone still on the old version
   sees the update note in start_here.

## If something goes wrong

Push a fix with a higher version number. Don't rewrite history on `main`; members pull whatever is on it.
