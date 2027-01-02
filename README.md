# Shelfgap

A quick way to manage Plex playlists and collections: search the whole library as you type, filter it,
select many titles at once, reorder by dragging or typing a position, and undo a deleted list.
It uses Plex's own API and never opens Plex's database.

![The library as posters, in dark colors](docs/library.png)

It can also:

- build lists from a web address, pasted text, a file or a TMDB list, and remember what you didn't have
- see which titles are on the most of your top lists
- show missing and upcoming episodes, movies missing from a series, and everything you want in one place
- show what to watch next, and where to stream, rent or buy what you don't have
- fill a playlist for you by mood, genre, length and rating, and refresh it every week if you like
- point out titles that Plex may have matched wrongly
- show how full and how healthy your drives are, and where space could be won back
- keep a weekly record of everything you own, in case a drive fails

It never deletes a media file.

## Install

You need a Linux machine with Docker and Docker Compose 2, and a Plex server that you own. Plex can run on the same machine or another.

1. Make a folder and put [compose.yaml](compose.yaml) in it.
2. If you want to change something, copy [.env.example](.env.example) to `.env` in the same folder and edit it.
3. In that folder, run `docker compose up -d`.
4. Open `http://<address of the machine>:8090` and choose a password for Shelfgap.
5. Choose **Sign in with Plex** and type the code at plex.tv/link, using the account that owns the server.

Do steps 4 and 5 right away, because the first person to open a new Shelfgap chooses its password. The first read of a
large library takes a few minutes.

To update, run `docker compose pull` and then `docker compose up -d`. Your sign-in, lists and history are kept.

## Settings

Every setting is optional and explained in [.env.example](.env.example). After a change, run `docker compose up -d` again.

- **Plex runs somewhere else:** set `PLEX_URL`.
- **Your drives aren't mounted under `/mnt`:** set `DRIVES`, for example to `/media`. This is only used for the drive pages.
- **You forgot the password:** set `APP_PASSWORD` to a new one.

Change or remove the password under **Settings**, at the bottom of the side panel. Shelfgap uses plain HTTP, so keep it on your home
network and don't open its port to the internet.

## Filters and people

**More filters** has every filter your Plex server offers, such as actor, director, studio, age rating, resolution and
audio language. They add up, and each can also leave titles out.

Click a name in a title's details to see everything you own with that person, by role. **Movies you don't have** looks up
the rest on TMDB, which needs a free TMDB key. Shelfgap sends TMDB the person's name and the TMDB numbers of a few movies
you own with them, to find the right person.

## Titles you don't have, and how things look

Click a title you don't have, in **Still missing**, in an import or in **Movies you don't have**, to see its details from
TMDB. This uses the same free key. Shelfgap sends TMDB the title's number or IMDb ID, or its name and year if there is
no other way. Covers for these titles are looked up the same way as they come into view, and kept. Your browser loads the
pictures from TMDB directly.

**Rows**, **Posters** and the two size sliders sit right above the titles on every screen. **Settings**, at the bottom of the side
panel, has light, dark, and auto colors. Auto follows your computer. Each browser remembers its own choices.

## Wanted

**Wanted** puts everything you're missing in one list, each title once: from the lists you imported, from movie series you
own part of, and from people you keep with **Keep in Wanted** on their page. The titles that most of them ask for come first.

**Movie series** shows how much of each series you have. Press **Check my movies** once to start it. Shelfgap then sends
TMDB the numbers of your movies, which takes about 20 minutes for 7,000 movies. After that it only looks up new movies
when the library refreshes, and checks each series again every two weeks. This needs the free TMDB key.

### Where to watch

The window about a title you don't have shows which services stream, rent or sell it, in the country you choose. To see it for
everything in **Wanted**, press **Show where to watch** there. Shelfgap then asks TMDB about each wanted title and again once
a week. Under **My services** you tick what you subscribe to, and can then show only what is on those. The data comes from
[JustWatch](https://www.justwatch.com) by way of TMDB.

## Titles to fix

**Titles to fix**, under **Settings** at the bottom of the side panel, lists what Plex didn't match, what has no poster, and what may be matched to the wrong title.
For the last one Shelfgap compares the title and year in the name of the file or folder with what Plex shows. A name without
a year isn't checked. Shelfgap changes nothing here: open the title in Plex to fix it, or choose **It's right**.

## File names

**File names**, under **Settings**, compares your files and folders with
[Plex's naming guide](https://support.plex.tv/articles/naming-and-organizing-your-tv-show-files/) and shows the name by the
guide beside each. **Worth fixing** is what can lead Plex wrong, such as a missing year or S01E01, or a folder too many around a show. **Only style** is what Plex
reads fine.

### Renaming

Shelfgap can only read your drives, so at first it only shows this. To let it rename, turn on an optional add-on in a second
container: put `COMPOSE_PROFILES=rename` in `.env` (or `health,rename` for both add-ons) and run `docker compose up -d`. The
add-on can rename files and folders, make folders, remove empty ones, and write a text file with old names. It can't overwrite a
file, or delete one other than that text file, and it has no network access. The app itself still only reads.

Then tick titles under **Worth fixing**, up to 25 at a time, or under **Only style**, up to 100, and press **Preview**. It lists every file with its new name, and
nothing changes until you confirm. Subtitles and pictures go along. Plex then reads the new names, and Shelfgap puts back what
Plex forgets about a show whose folder changed, such as its collections, poster and settings. **Put back**, under **Renamed**,
gives a batch its old names again.

The preview has two choices. **Keep the quality in the names** ends them with what the old ones say, such as `[1080p BluRay]`.
**Leave a text file with the old names** puts `Old names.txt` in the folder of each movie or show. **Put back** removes it
again, unless you changed it.

Start with one or two titles. Shelfgap leaves a file alone if its number differs from what Plex shows, because it can't know
which of the two is right. Other programs that use the files, such as a torrent program, won't find them under the new names.

To turn it off, run `docker compose rm -sf rename` and take `rename` out of `.env`.

**Episodes without a name** fills in names in Plex, for episodes that it only calls "Episode 5". The names come from the
episode guide, so the missing episodes check has to have run once. Nothing changes until you choose the shows and press the
button, and **Put old names back** undoes it.

## Free up space, and the library record

Both are under **Settings** at the bottom of the side panel.

**Free up space** lists extra copies, titles you have watched, and low-quality ones, and adds up their size. It only
reports. Shelfgap never deletes a media file.

**Library record** is a list of every title, episode, file and playlist, saved once a week and with **Save one now**. If a
drive fails, **What's gone since?** compares it with your library and names what to replace. Records are kept in Shelfgap's
data volume, so download one now and then and keep it somewhere else. They are not a copy of your media.

## Importing a list

Choose **Imported lists**, then paste the address of the page a list is on, the titles themselves, or a link to a public
TMDB list, or choose a CSV file (IMDb and Letterboxd exports both work). Shelfgap shows what you own, what needs a look
and what's missing before it creates anything. TMDB links need a free TMDB key, which Shelfgap asks for once and keeps
in its data volume.

Under **What is on it?** you can say that a list has TV shows, movies, or both. It then only looks among those, unless the list
itself says what a title is.

**Episodes** is for lists such as "the 25 best episodes". Choose the series, or add several, and Shelfgap looks for the
episodes in all of them. It asks when a title fits more than one, unless the list says which it is. If you leave the box
empty, the list itself has to name its series. Shelfgap goes by title and by season and episode number, asks when the two
don't agree, and makes a playlist: best first, in the list's order, or in season order. The titles of episodes you don't have come from the episode guide, once the
missing episodes check has run.

You can paste many addresses, one on each line. Shelfgap reads each page and shows a result for it. Then you put them all
in one list, or keep each as a list of its own. It follows a site's robots.txt and says who it is, so some
sites, such as IMDb, refuse. Copy and paste the list from those. Pages that only build their list in a browser need
that too. Shelfgap only reads pages from the public internet, never from your own network.

You can paste a whole web page. Shelfgap looks for what repeats, such as a rank above each title or a year below it, and
uses your library to tell titles from scores, plots and names. **Left out** shows the other lines, and any of them can be
put back as a title. This happens on your own server.

Shelfgap remembers the whole list you imported. Open the playlist or collection and choose **Still missing** to see what
you don't have yet. When a missing title turns up in Plex, Shelfgap offers to add it at its place in the original order.
A list you imported before this feature existed can be imported again: choose "Add to" and the list's name, and only
the missing titles are new.

You can also paste many lists in one go, such as the pages with the top 10 of many people, one page after another.
Shelfgap sees where the count starts over or where a new heading of the same kind begins, and names each list after its
heading. If it was one list after all, press **It's one list**.

### Filmographies

Under **Imported lists**, **Filmographies** has the directors and actors of your movies. Tick some and press **Make lists**. Shelfgap
looks up what each of them made on TMDB and keeps a list per person, oldest first, with what you don't have yet. The lists go in
a folder called Directors or Actors, and stay in Shelfgap until you press **Put in Plex**. Make one again later to add new movies to it.

The search box finds the people of your library at once, and everyone else on TMDB a moment later. Press **Make a list** next to a
name for just that one.

**Paste names** takes one name on each line, everything on a page that lists people, or an IMDb export, and shows who it found.
Movies that aren't out yet are left out, and so are little-known ones and, for actors, uncredited parts and appearances as themselves. A
little-known movie that you own is there. Plex only hands out the first few actors of each movie at once, so the numbers beside
actors are lower than what you own. Their lists are complete. This needs the free TMDB key, and sends TMDB the names, what you type in the search box and the
TMDB numbers of a few of your movies. Filmographies don't count in Most listed, because they have everything someone made and not only the best.

### Folders

Keep playlists and collections together in folders. Press **New folder** under Playlists in the side panel, then **Add
lists**. Click a folder to see what is in it, to move lists or take them out, and to change its name. You can also drag lists onto a folder,
or onto "Main list (no folder)" to take them out. Ctrl or Shift and a click choose several. A playlist made from
a kept list starts in the folder of that list. Deleting a folder keeps its lists.

### In Plex or not

Every playlist and collection says whether it is in Plex. **Take out of Plex** removes it there, and Shelfgap keeps it with its
titles, order, folder and poster. It stays in the side panel, marked "not in Plex", until you press **Put in Plex**. On a
folder's page, tick several to do it with all of them at once. Smart lists have to stay in Plex, because Shelfgap can't bring back their filter.

### Kept lists and Most listed

**Kept lists** has every list you imported as it was published, with its name, link and date. They stay in Shelfgap, in
folders if you like, and don't fill up Plex. Tick the ones you want there and press **Put in Plex**. Each
folder has a short name, such as CC, that stands in front of its playlists, so they stay together and you can still read the
rest below a poster. Press **Edit** at a folder to change it: you see the new names first, and can put the old ones back. **Take out of Plex** removes the ones you tick, and the lists stay here.

**Duplicate lists** in the Settings menu finds playlists and kept lists that you have twice. The newest copy is kept, and the
others are ticked for you if their titles are mostly the same. You see them all before anything goes, and **Undo** or
**Recently deleted** brings them back.

**Most listed** in the side panel shows which movies and shows are on the most of your lists. At the top, choose all lists
or one folder. A folder's own page has the button too. Titles on as many lists are put in order by points, and you can
also go by points alone. Think of each list as a jury member: first place gets 100 points, number 10 gets 87, number 50
gets 55 and number 100 gets 38, and the points are added up. How long a list is doesn't change that. A list without an
order gives all its titles the same, 73 points or fewer. **High places first** makes places matter more.

**Why?** shows which lists a title is on, **On one list only** shows what a single list loves and no other mentions,
**Watch next** shows the ones that you own and haven't watched, and **Make a list** turns the top into a playlist or
collection.

### Following a TMDB list

A list imported from a TMDB link is read again once a day, or when you press **Check TMDB now** on
the list. New titles go to **Still missing**, or are offered to add if you have them, and **What changed on TMDB** shows the
changes. Shelfgap doesn't change the list in Plex by itself.

## Surprise me

**Surprise me** in the side panel fills a playlist with movies, TV episodes or both from your own library. Choose moods or
genres, a rating, how much to pick, and any of Plex's filters, such as an actor or an age rating. Keep the picks you like
and roll the rest again. Save your choices as a recipe to use them another day, or to refill the same playlist.

It picks by chance from what Plex knows about your titles. Nothing is looked up online.

**Refresh by itself** is off until you choose a time. It then rolls a recipe again every day, week or month and replaces everything in its playlist. The version before
is kept in **Recently deleted**. If nothing fits, the playlist stays as it was. The times follow the time zone of your browser.

## Missing episodes

After each refresh, Shelfgap compares your episodes with [TVmaze](https://www.tvmaze.com)'s free guide (CC BY-SA). It
lists everything you're missing, and you can narrow it to a period, to episodes after your last one, or to gaps. The first
check looks up every show and takes roughly 30 minutes for 1,000 shows. Later checks only fetch shows that changed. Shelfgap sends TVmaze each show's
public ID, or its title and nothing else. With `SYNC_HOURS=0` it only checks when you press Check now.

**Coming up**, on the same page, shows new episodes of your shows that have a date but haven't aired yet.

## Drives

Click a drive in the side panel for its health, what uses the space, how fast it fills and its largest titles.

Each drive's own health report needs administrator access to the drives, so that is an optional add-on in a second
container. Put `COMPOSE_PROFILES=health` in `.env` and run `docker compose up -d`. The add-on asks each drive for its
report once an hour, has no network access, and passes the answers to Shelfgap. Shelfgap itself gets no access to
the drives. To turn it off, run `docker compose rm -sf health` and remove the line.

Some USB cases don't pass the health report on. Linux blocks it for Seagate's USB drives, because the request makes some of
them crash. Shelfgap then shows the file system errors that Linux has seen.

## Why it works this way

Also in the Settings menu, and behind **Why?** next to a choice.

### Short names in front of playlists

Plex shows playlists as a grid of posters and cuts off long names, so a long folder name in front would hide the part
that tells them apart. Plex has no folders for playlists either, so your folders are in Shelfgap only. In Plex, a
short name such as CC keeps the playlists of a folder next to each other when they are sorted by name.

### Lists that stay in Shelfgap

Every playlist in Plex shows up in the same grid, so hundreds of them make it hard to find the ones you use. Shelfgap
keeps every list you import, in folders, and you choose which ones go to Plex. They still count in Most
listed, and you can send one to Plex later.

### The year in file and folder names

Many movies and shows share a title. Plex goes by the name of the file or folder to find out which one you have, and
the year settles it. It also helps if Plex ever has to read your library anew.

### Worth fixing and Only style

Worth fixing has names that Plex can get wrong, such as one without a year. Only style has names that Plex reads fine
and that only look different from its guide. Renaming those is a matter of taste, so nothing is ticked for you.

### Renaming is off until you turn it on

Shelfgap itself can only read your drives, so a mistake in it can't harm your files. Renaming needs permission to
change them, so it is a separate add-on that you turn on yourself. It never deletes or overwrites a movie or episode,
shows every new name first, and can put the old ones back.

## Good to know

- Click a movie, show or episode to see its description, cast, files and, for a show, its seasons.
- A playlist holds episodes, so adding a show adds its episodes. Collections hold whole shows.
- A collection holds titles from one library.
- The side panel folds by section and remembers it. Point at a list and click its star to pin it to the top. Drag the panel edge to change its width.
- Smart lists can be renamed or deleted, but Plex picks their titles. Deleting one can't be undone.
- A restored list gets its titles, order, name and description back, but not a custom poster.
- The Plex sign-in, the password (as a hash) and your saved lists are in the `shelfgap-data` Docker volume.
- To uninstall: `docker compose --profile health --profile rename down`, and add `-v` to delete the saved data too.

## What Shelfgap sends out

There are no accounts, ads or usage statistics. Shelfgap talks to your Plex server, to plex.tv when you sign in, to TVmaze
for the episode guide, to TMDB once you give it a key (it sends the titles or numbers it looks up), and to the sites whose addresses you import. The sections above say what each of them gets.

## Working on Shelfgap

`sudo ./install.sh` builds the image from this folder and starts it. `./update.sh` gets the newest code on your own computer,
copies it to your server over SSH and runs `install.sh` there.

Run the tests with `pip install -r requirements.txt pytest` and `PYTHONPATH=. pytest`. Most need a throwaway Plex server
and are skipped without one: set `PLEX_TEST_URL`, and never point it at your own library.

Pushing a tag such as `v1.0.0` builds the image and publishes it.

## License and credits

[MIT](LICENSE). Episode data comes from [TVmaze](https://www.tvmaze.com) under CC BY-SA. This product uses the TMDB API but
is not endorsed or certified by TMDB. Shelfgap is not made by or connected to Plex.
