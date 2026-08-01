# -*- coding: utf-8 -*-
"""Two-stage repair script for poster/fanart artwork across the whole
library:

1. Fixes LOCAL posters/fanarts whose referenced file no longer exists but
   for which a replacement file exists in the movie's current folder (pure
   local, no network access, no re-scraping).
2. Detects movies that probably need an online refresh for their poster to
   display (no "poster" row at all, or a local 'thumb' never cached by
   Kodi) and offers a grouped online refresh (VideoLibrary.RefreshMovie)
   just for those.

Not exposed in the context menu (see addon.xml): the refresh after a move
is now automatic via context.py. This script stays usable on demand for the
whole library by uncommenting its <item> in addon.xml. Modifies nothing
until the user confirms each step.
"""

import os
import sys

import xbmc
import xbmcaddon
import xbmcgui

ADDON = xbmcaddon.Addon()
ADDON_PATH = ADDON.getAddonInfo('path')
sys.path.insert(0, os.path.join(ADDON_PATH, 'resources', 'lib'))

import errors  # noqa: E402
import videodb  # noqa: E402

DIALOG = xbmcgui.Dialog()


def _(string_id, *args):
    text = ADDON.getLocalizedString(string_id)
    return text % args if args else text


def _repair_local_art():
    """Stage 1: broken local posters/fanarts, repairable without network."""
    try:
        report = videodb.find_broken_local_art()
    except videodb.VideoDbError as e:
        xbmc.log('[context.movemovie] repair: %s' % e, xbmc.LOGERROR)
        DIALOG.ok(ADDON.getAddonInfo('name'), _(30015, errors.localize(ADDON, e)))
        return

    fixes = report['broken']

    if not fixes:
        # Counters + a sample of "not local" URLs shown even when nothing is
        # found: lets you check what the scan actually saw, instead of
        # wrongly assuming everything is fine if the local/remote detection
        # doesn't recognize the real URL format.
        details = _(30031, report['movies_scanned'], report['total_art_rows'], report['local_art_checked'])
        if report['skipped_samples']:
            details += '\n\n' + _(30037) + '\n' + '\n'.join(report['skipped_samples'])
        DIALOG.textviewer(ADDON.getAddonInfo('name'), details)
        return

    fixable = [f for f in fixes if f['candidate_path']]
    unfixable = [f for f in fixes if not f['candidate_path']]

    lines = ['%s (%s)\n-> %s' % (f['movie_title'], f['art_type'], f['candidate_path']) for f in fixable]
    lines += [_(30034, f['movie_title'], f['art_type']) for f in unfixable]

    DIALOG.textviewer(_(30032, len(fixable), len(unfixable)), '\n\n'.join(lines))

    if not fixable:
        return

    if not DIALOG.yesno(heading=ADDON.getAddonInfo('name'), message=_(30033, len(fixable))):
        return

    try:
        applied = videodb.apply_art_repair(fixable)
    except videodb.VideoDbError as e:
        xbmc.log('[context.movemovie] repair: %s' % e, xbmc.LOGERROR)
        DIALOG.ok(ADDON.getAddonInfo('name'), _(30015, errors.localize(ADDON, e)))
        return

    xbmc.log('[context.movemovie] repair: %d jaquette(s)/fanart(s) corrigee(s)' % applied, xbmc.LOGINFO)
    DIALOG.notification(ADDON.getAddonInfo('name'), _(30035, applied), icon=xbmcgui.NOTIFICATION_INFO)


def _refresh_needed_movies():
    """Stage 2: movies whose poster probably isn't displaying — needs an
    online refresh (network, re-scraping), hence explicit confirmation
    before starting anything."""
    try:
        needed = videodb.find_movies_needing_refresh()
    except videodb.VideoDbError as e:
        xbmc.log('[context.movemovie] repair: %s' % e, xbmc.LOGERROR)
        DIALOG.ok(ADDON.getAddonInfo('name'), _(30015, errors.localize(ADDON, e)))
        return

    if not needed:
        DIALOG.ok(ADDON.getAddonInfo('name'), _(30038))
        return

    if not DIALOG.yesno(heading=ADDON.getAddonInfo('name'), message=_(30039, len(needed))):
        return

    progress = xbmcgui.DialogProgress()
    progress.create(ADDON.getAddonInfo('name'), _(30040))
    cancelled = []

    def on_progress(index, total, title):
        if progress.iscanceled():
            cancelled.append(True)
            return True
        percent = int(index * 100 / total) if total else 0
        progress.update(percent, _(30041, index + 1, total, title))
        return False

    try:
        successes, failures = videodb.refresh_movies(needed, progress_callback=on_progress)
    finally:
        progress.close()

    xbmc.log('[context.movemovie] repair: refresh %d succes, %d echec(s), annule=%s'
              % (successes, len(failures), bool(cancelled)), xbmc.LOGINFO)

    if failures:
        lines = ['%s: %s' % (title, msg) for title, msg in failures]
        DIALOG.textviewer(_(30042, successes, len(failures)), '\n'.join(lines))
    else:
        DIALOG.notification(ADDON.getAddonInfo('name'), _(30043, successes), icon=xbmcgui.NOTIFICATION_INFO)


def main():
    DIALOG.notification(ADDON.getAddonInfo('name'), _(30030), icon=xbmcgui.NOTIFICATION_INFO)
    _repair_local_art()
    _refresh_needed_movies()


if __name__ == '__main__':
    main()
