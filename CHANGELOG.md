# Changes

## 1.18.0

- **Filmographies**, under Imported lists: choose directors or actors, and each gets a list of all their movies, oldest first, with what you don't have. The ones on most of your lists come first, or the ones you own the most of.
- The search box there finds anyone on TMDB, also if you own nothing by them yet.
- **Paste names** takes names from anywhere, such as a page with the best directors or an IMDb export, and shows who they are.
- A director's or actor's page has a button for it too.
- These lists go into the folders Directors and Actors, stay in Shelfgap until you press **Put in Plex**, and don't count in Most listed.

## 1.17.0

- **Put in Plex** and **Take out of Plex** on every playlist and collection. Shelfgap keeps the ones you take out, with their titles, order, folder and poster, and puts them back as they were.
- Every list shows whether it is in Plex. On a folder's page you can move many in or out at once.
- Kept lists use the same two buttons, and the list stays in its folder in the side panel when you take it out.

## 1.16.0

- **Drag and drop:** drag playlists and collections onto a folder in the side panel, or onto **Main list (no folder)** to take them out. Ctrl or Shift and a click choose several. **Undo** moves them back.
- Moving lists shows in the side panel at once, also with many lists or a busy Plex.
- **Main list (no folder)** is the first choice wherever you choose a folder for a list.
- **Make a list** under Most listed asks for the name, the kind and a folder right there, and then shows the new list.
- A list made from many kept lists no longer hides in their folder.

## 1.15.0

- **Most listed**, which was called Combined ranking, is in the side panel. It shows which movies and shows are on the most of your lists.
- Count all lists or only one folder: that is now the first choice on the page, and each folder has a **Most listed** button of its own.
- The order goes by the number of lists first. You can still go by points, which also count how high a title is.

## 1.14.1

- **Folders are easier to find:** **New folder** is in the side panel, right under Playlists. Clicking a folder shows what is in it, with **Add lists** to put more there.
- The first load says that it is loading, shows everything when it is done, and tries again by itself if something didn't answer.
- After an update, an open page reloads by itself, unless you are in the middle of something.

## 1.14.0

- **Your own folders** for playlists and collections: press **Folders** in the side panel to make them, tick lists and move many at once. You can also choose a folder when you make or edit a list. Folders are only in Shelfgap, and moving a list changes nothing in Plex.
- Folders of kept lists are the same folders. You can rename them, and delete them without losing what is in them.

## 1.13.0

- **Why?** next to some choices opens the reason for them: short names in front of playlists, lists that stay in Shelfgap, years in file names, and renaming being off at first. **Why it works this way** in the Settings menu has them all.

## 1.12.0

- **Short names for folders:** a folder of kept lists can have a short name, such as CC, which stands in front of each playlist made from it. Plex often shows only the start of a name, so the part that matters is visible again.
- Changing the short name renames the playlists that are in Plex already, whatever stood in front of them. You see the new names first, and you can put the old ones back later too.
- **Duplicate lists** also recognizes copies that have another name for the same folder in front.

## 1.11.1

- **Duplicate lists**, in the Settings menu, shows playlists and kept lists that you have twice. The newest copy of each stays, you choose which others go, and Undo or Recently deleted brings them back.
- Making a playlist that is in Plex already, with the same name and mostly the same titles, uses that one and adds what it lacks.
- Importing a list again into another folder moves it there, and no longer makes a second one.

## 1.11.0

- **Folders in the side panel:** playlists made from kept lists in a folder are one line there, which opens when you click it. The menus for choosing a list and the lists on the import page have the same folders.

## 1.10.1

- **Importing many lists:** titles that share a place, such as "3 (tie)", are all found, and lists with such places are no longer missed or run together with the next one.
- Fewer dates, directors and remarks are taken for titles or years.
- Importing a list again into the same folder replaces the one that was there.

## 1.10.0

- **Rename titles under Only style** too, up to 100 at a time. It only makes the names tidier, so nothing is ticked for you.
- **Keep the quality:** new names can end with what the old ones say about it, such as [1080p BluRay]. This is on from the start, and you can turn it off in the preview.
- **Old names.txt:** the preview can also leave a text file in each folder with the old name of every file. Putting the batch back takes the text file away, unless you changed it.
- A movie in a folder that other movies use too, such as "Alien Collection", stays in that folder and gets its own folder inside it.
- If a rename is refused halfway, the step before it is now put back in every case.

## 1.9.0

- **Many lists in one document:** paste the pages of many people's top 10s one after another, and Shelfgap makes a list of each, with its own name. A title that could be more than one movie is asked about once for all of them.
- **Kept lists**, which was called Sources: every list you import stays in Shelfgap, and you can sort them into folders. Tick the ones you want and make playlists of them in Plex, with something like "Critics: " in front of each name. Take them out of Plex again whenever you like.
- **Combined ranking** can be made from one folder.
- Titles are found better on pages that put the name of the director between the number and the title.
- Very long texts can be pasted without freezing the browser.
- A page that was open while Shelfgap was updated now asks you to reload it, instead of showing an odd error.

## 1.8.0

- **Rename files** that Plex can get wrong, under **Settings**, then **File names**. You see every new name first, choose up to 25 titles at a time, and can put each batch back. Subtitles and pictures go along, and playlists and collections stay as they are.
- A show whose season folders are inside a folder such as "Show S01-S06 (2011-)" gets one folder with its name, right in the library folder. A folder that other titles use too stays.
- A movie such as "Blade.Runner.2049.mkv" counts as having no year, because the one in its name belongs to the title.
- **File names** can be filtered and sorted by library.
- Renaming is off until you turn it on, because Shelfgap can only read your drives. It needs an add-on: put `rename` in `COMPOSE_PROFILES` in `.env`, then run `docker compose up -d`. The add-on can't delete or overwrite a file.

## 1.7.0

- **File names**, under **Settings**: which files and folders don't follow Plex's naming guide, with the name by the guide beside each. What can lead Plex wrong is kept apart from what is only style. Shelfgap never renames a file.
- **Episodes without a name:** fill in the names of episodes that Plex only calls "Episode 5", from the episode guide. Only the ones you choose, and you can put the old names back.

## 1.6.0

- **Import a list of episodes of several series:** choose **Episodes** under **What is on it?** and add each series. Shelfgap looks for the episodes in all of them, and asks when a title fits more than one. Left empty, the list itself has to name the series.

## 1.5.0

- **Import a list of episodes**, such as the 25 best of a series: choose **Episodes of one series** under **What is on it?**. Shelfgap finds them by season and episode number or by title, and makes a playlist: best first, in the list's order, or in season order.

## 1.4.0

- **Imports find more of what you own.** Plex adds a year or country to some titles, such as "Doctor Who (2005)" or "The Office (US)", and lists don't. Shelfgap now sees that they are the same. Lists you imported before profit too.
- **What is on it?** When you import a list, you can say that it has TV shows, movies, or both, so a show isn't taken for a movie with the same name.
- Titles that start with "Star" are no longer left out of some pasted lists, and "S.W.A.T." and "SWAT" count as the same title.
- A list that gives the year of a later season, or a shorter name for a show, now asks you whether yours is the one.
- More shows are found for the missing episodes report.

## 1.3.1

- **Settings:** one menu at the bottom of the side panel now holds the colors, the password, Free up space, Library record, Titles to fix, and About and credits.
- The credits page shows the TVmaze icon.

## 1.3.0

- **Watch next:** the best titles of your combined ranking that you own and haven't watched.
- **Where to watch:** see which services stream, rent or sell a title you don't have, in your country. **Wanted** can show it for everything at once, and only what is on the services you have. The data comes from JustWatch by way of TMDB.
- **Playlists that refresh by themselves:** a Surprise me recipe can refill its playlist every day, week or month. It is off until you choose a time.
- **Coming up:** new episodes of the shows you own, by date. It is under **Episodes**, next to the missing ones.
- **Titles to fix:** what Plex didn't match, may have matched to something else than the file says, or has no poster for.
- **About and credits:** where the information comes from, at the bottom of the side panel.

## 1.2.0

- **Import from an address:** paste the address of the page a list is on, or many addresses at once. Lists spread over several pages can be read to the end. If a site doesn't let programs read it, you can still paste its list.
- **Sources:** Shelfgap keeps the name, link and date of every list you import. A playlist or collection can have several, and its page shows them as credits.
- **Descriptions:** give a list a description when you make it, or add one later, with its sources if you like. Plex shows it too.
- **Combined ranking:** put any number of top lists together into one ranking, see why each title is where it is, and make a list from the top. **On one list only** shows the odd ones out.

## 1.1.0

- **Import:** paste a whole web page or article. Shelfgap finds the titles between the scores, plots and names, and shows what it left out.
- **Please check:** say yes or no to each suggested match, or yes to all of them at once.
- **Waiting:** a message and a waiting cursor show what Shelfgap is doing whenever an action takes more than a moment. Pressing a button twice no longer makes two lists.
- **Speed:** Shelfgap now gets the lists of people ahead of time, and keeps them when you change a list, so people pages open faster. Collections in a set order take fewer steps to make, and imports are matched faster.

## 1.0.0

The first public version.

- **Lists:** make, edit, reorder and delete Plex playlists and collections. Deleted lists can be restored.
- **Library:** search as you type, every filter Plex offers, and people pages. Rows or posters in any size, light or dark.
- **Import:** build a list from pasted text, a CSV file or a TMDB list, and keep track of the titles you don't have yet. TMDB lists are checked once a day.
- **Wanted:** movies missing from a series, from your lists and from people you follow, in one place.
- **Missing episodes:** compares your shows with TVmaze.
- **Surprise me:** fills a playlist by mood, genre, length, rating and more, with recipes you can use again.
- **Drives:** space, growth and health, where space could be won back, and a weekly record of your library.
