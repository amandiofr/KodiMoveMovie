# -*- coding: utf-8 -*-
"""Reads the addon's settings."""

import xbmcvfs


def get_folders(root):
    """Lists the subfolders that actually exist under `root` (the current
    movie's parent folder, deduced by context.py — no configurable root
    folder setting).

    No predefined list either: the list offered to the user is exactly the
    folders already present on disk (this addon never creates a folder)."""
    dirs, _files = xbmcvfs.listdir(root)
    return sorted(d.rstrip('/') for d in dirs)
