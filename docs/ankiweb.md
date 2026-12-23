# Syncing with AnkiWeb

With sync on, reviews from the handheld reach your phone and desktop, and theirs reach the handheld. The server syncs
when the handheld uploads reviews and when it asks for new cards.

**This has only been tested with Anki's own sync server on the same computer, never with the real AnkiWeb.** So back
up first, and start with one review.

The server only ever merges changes. When Anki says that one side has to replace the other (a "full sync"), the
server stops and leaves both as they are, for you to settle.

The paths below are from the server's folder. `db` is the folder that `collection_dir` names in `server_config.json`.

## Turning it on

Do these in order.

1. **If the handheld has been used with another server**, such as the [build guide](build-guide.md)'s test one, send what
   it has to that one first. With that server running, hold page down, until the handheld's home screen no longer says
   that there are answers to send. Then stop that server. A server only takes answers for cards it gave out itself: this
   one would reject them, and the handheld would delete them. Don't rate anything more until step 9 has brought your own
   cards.
2. Stop this server, and quit Anki if it has this collection open.
3. Copy the whole collection folder somewhere safe, if there is one:

   ```sh
   cp -Rp db ~/anki-collection-backup
   ```

4. Put your AnkiWeb login in `anki_credentials.json`, if it isn't there already, and make it private:

   ```json
   {"username": "you@example.com", "password": "your password"}
   ```

   ```sh
   chmod 600 anki_credentials.json
   ```

   The server only reads this to log in. After that it uses a login key, which it keeps in `ankiweb_login.json`.
5. In `server_config.json`, set `"ankiweb": true`. If there's no such file yet, make it first with
   `cp -n server_config.example.json server_config.json`.
6. See where things stand. This changes nothing:

   ```sh
   venv/bin/python -W ignore -m server.ankiweb status
   ```

7. Sync. The first time can take a while if there are many pictures:

   ```sh
   venv/bin/python -W ignore -m server.ankiweb sync
   ```

8. Start the server: `venv/bin/python -W ignore sync_server.py`. Its access key is `access_key` in
   `server_config.json`.
9. **Give the handheld this server's key.** On its SD card's `config.txt`, set `access_key` to that key, and
   `server_url` to this computer's address. Put the card back and hold page down. It downloads your cards, which can
   take a few minutes. Press a colored button: the card has to be one of yours. If it's a test card, or the handheld
   says it can't sync, sort that out before you rate anything.
10. Rate one card on the handheld, and hold page down again. Then sync your phone and check that the review is there: in
    the browser, open the card's info and look at its history.

## Starting from what's on AnkiWeb

If the server has no collection yet, or one with no cards, run this in place of steps 6 and 7, then carry on from step 8:

```sh
venv/bin/python -W ignore -m server.ankiweb first-download
```

It refuses if the collection has any cards.

## If you use FSRS

Review and sync when you like. An answer gets the interval, due date and memory state for the day you gave it, even if it
reaches the server days later. That goes for cards without FSRS too.

This was tested on made-up cards on one computer, against Anki's own scheduler, up to 30 days late. It hasn't been tried
on a real collection, or with the real AnkiWeb. So check it once on your own cards, after step 9:

1. Sync Anki on your computer and study a deck there. Note the card it shows, turn it over, and note the time over
   **Good**. Don't answer it: close the deck.
2. Go through the cards on the handheld until that one comes, and rate it Good. If it doesn't come, pick another card.
3. Sync the handheld, then Anki. The card's info should show about that interval.

It can be a few days off for a long one: Anki prefers days with fewer reviews, and the server doesn't. If it's far off,
stop, and don't review more on the handheld.

What still differs is small: see "Where a late answer still differs" in [the design doc](design.md#applying-reviews).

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
