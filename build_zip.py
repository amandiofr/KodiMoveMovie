#!/usr/bin/env python3
"""Rebuilds context.movemovie.zip from the context.movemovie/ folder, with
internal paths using '/' (per the ZIP spec - PowerShell's Compress-Archive
uses backslashes, which Kodi's zip reader rejects), without
__pycache__/*.pyc.
"""
import os
import zipfile

ROOT_DIR = 'context.movemovie'
ZIP_PATH = 'context.movemovie.zip'


def main():
    base = os.path.dirname(ROOT_DIR) or '.'

    if os.path.exists(ZIP_PATH):
        os.remove(ZIP_PATH)

    with zipfile.ZipFile(ZIP_PATH, 'w', zipfile.ZIP_DEFLATED) as zf:
        for dirpath, dirnames, filenames in os.walk(ROOT_DIR):
            dirnames[:] = [d for d in dirnames if d != '__pycache__']
            for filename in sorted(filenames):
                if filename.endswith('.pyc'):
                    continue
                file_path = os.path.join(dirpath, filename)
                arcname = os.path.relpath(file_path, base).replace(os.sep, '/')
                zf.write(file_path, arcname)

    print('Built %s' % ZIP_PATH)


if __name__ == '__main__':
    main()
