# Syncing with AnkiWeb

With sync on, reviews from the handheld reach your phone and desktop, and theirs reach the handheld. The server syncs
when the handheld uploads reviews and when it asks for new cards.

**This has only been tested with Anki's own sync server on the same computer, never with the real AnkiWeb.** So back
up first, and start with one review.

The server only ever merges changes. When Anki says that one side has to replace the other (a "full sync"), the
server stops and leaves both as they are, for you to settle.

The paths below are from the server's folder. `db` is the folder that `collection_dir` names in `server_config.json`.

## Turning it on

1. Stop the server, and quit Anki if it has this collection open.
2. Copy the whole collection folder somewhere safe:

   ```sh
   cp -Rp db ~/anki-collection-backup
   ```

3. Put your AnkiWeb login in `anki_credentials.json`, if it isn't there already, and make it private:

   ```json
   {"username": "you@example.com", "password": "your password"}
   ```

   ```sh
   chmod 600 anki_credentials.json
   ```

   The server only reads this to log in. After that it uses a login key, which it keeps in `ankiweb_login.json`.
4. In `server_config.json`, set `"ankiweb": true`.
5. See where things stand. This changes nothing:

   ```sh
   venv/bin/python -W ignore -m server.ankiweb status
   ```

6. Sync. The first time can take a while if there are many pictures:

   ```sh
   venv/bin/python -W ignore -m server.ankiweb sync
   ```

7. Start the server. Review one card on the handheld and sync it. Then sync your phone and check that the review is
   there: in the browser, open the card's info and look at its history.

## Starting from what's on AnkiWeb

If the server has no collection yet, or one with no cards, stop the server and run this in place of step 6:

```sh
venv/bin/python -W ignore -m server.ankiweb first-download
```

It refuses if the collection has any cards.

## If something is wrong

`GET /api/v1/status` and the commands say what the problem is. Until it's fixed, uploads are refused and **the handheld
keeps its reviews**. You can still download cards and review. A command only exits with 0 if everything worked, pictures
and sounds included.

| Message | What to do |
| --- | --- |
| Couldn't reach AnkiWeb | Check the internet connection and try again. If it goes on, delete `ankiweb_login.json` |
| Refused the user name or password | Correct `anki_credentials.json` |
| Couldn't back up its collection | The server's log says why. The disk may be full |
| Can't use its Anki collection | If a newer version of Anki has opened it, the server's own `anki` package has to be updated. If it's damaged, put back a copy: see "Backups" below |
| Can't be merged | See the next section |
| AnkiWeb has no cards | Check that `anki_credentials.json` has the right account. If it does, and the server's cards are the ones you want, see "Keep the server's" below |
| The server's collection has no cards | Stop the server and run `first-download` |
| `collection.media` is empty, but it used to have files | Put the folder back. Syncing without it would delete those pictures on all your devices. If you did mean to delete them all, delete them in Anki on another device, then remove `collection.media.db2` here |

## When one side has to replace the other

This happens after some changes to note types, or if the two collections don't come from the same one. Decide which has
what you want. It's usually AnkiWeb, which has everything from your phone and desktop.

**Keep AnkiWeb's.** Reviews that the server had but couldn't send yet are lost, so first compare a card you reviewed
recently.

1. Stop the server.
2. Move `db/collection.anki2`, and any other file whose name starts with `collection.anki2`, somewhere safe. Leave the
   rest of `db`, above all `handheld.sqlite3`: it's how the server knows the cards on the handheld.
3. Run `first-download`, then start the server.

**Keep the server's.** This replaces what's on AnkiWeb, so sync your other devices first and be sure.

1. Stop the server.
2. In Anki on a computer, add a new profile (File > Switch Profile > Add), open it once and quit Anki.
3. Copy `db/collection.anki2` over the one in that profile's folder, which on a Mac is
   `~/Library/Application Support/Anki2/<profile name>/`. Copy the files in `db/collection.media` into its
   `collection.media` folder.
4. Open that profile, sync, and choose **Upload to AnkiWeb**.
5. Your other devices will ask too: choose **Download from AnkiWeb**.
6. Do the three steps under "Keep AnkiWeb's", which now has the server's cards.

## Backups

Before the first sync of each day, the server saves the collection, without its media files, in `db/handheld-backups/`.
It keeps the last 14. To look at one, make a new profile in Anki and open the file from there with File > Import: it
replaces everything in the profile that's open.

## Turning it off, or changing account

Set `"ankiweb": false` and restart the server. To forget the login, or to use another account, also delete
`ankiweb_login.json`.
