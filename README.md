# Routes

Start with [bin/routes.kin](bin/routes.kin). It uses five paths from the [shared route table](src/Routing/helpers.kin), runs example requests in memory and prints a paginated route listing. No web server is involved.

## Generate links from named routes

The [links command](bin/links.kin) uses the [same router as the listener](src/Http/Books.kin) without opening a socket. Only canonical routes have names, so `path('books.index')` generates `/books` even though `/books/` also matches.

```sh
kin build bin/links.kin
./build/links
```

```text
books.index: /books
books.show: https://books.example/books/A%2BB?tag=fiction&tag=classic
books.update: shadowed by /books/latest
```

`url()` encodes the decoded ID `A+B` once and preserves both query fields in order. For `books.update`, passing `latest` as the ID would target the literal `/books/latest` instead of `/books/{id}`. Kin returns `LinkFailure::Shadowed` before middleware runs. An actual PATCH to that path gets 405 because the literal route only supports GET and HEAD.

## Build a shelf link from nested fields

The offline [shelf-link command](bin/shelf-link.kin) validates a required `first` book and an optional `next` book. It generates a `books.shelf` link with one `book` parameter per title, in reading order regardless of submission order. Use public examples only: the link includes the submitted titles and authors.

```sh
kin build bin/shelf-link.kin
./build/shelf-link -- 'next[title]=C%2B%2B+%26+Tea&first[title]=Emma&first[author]=++Jane+Austen++'
# https://books.example/shelf?book=Emma%20by%20Jane%20Austen&book=C%2B%2B%20%26%20Tea
```

Each book requires a title of 1 to 160 characters. Both formats keep titles exactly as decoded. For optional authors, `#[TrimAscii]` removes leading and trailing ASCII spaces before the 80-character check. A spaces-only author adds no byline. Capitalization, internal spaces and nonbreaking spaces stay intact.

Omit the entire `next` section for one book. Even `next[author]=` starts the second book, so `first[title]=Emma&next[author]=` exits 1 and prints `{"next[title]":"missing"}` to stderr. `ValidationErrors::collect` keeps the validated books on success and distinguishes field errors from unexpected fields and configuration failures. The command prints only the field codes for invalid books, never the submitted values.

For one to eight books, use `--indexed` instead of `first` and `next`. Start at zero and leave no gaps. The command orders rows by index and keeps duplicate books. A repeated leaf in the same row is an error, even if one spelling percent-encodes the brackets.

```sh
./build/shelf-link -- --indexed 'books[2][title]=Emma&books[0][title]=Emma&books[1][title]=C%2B%2B'
# https://books.example/shelf?book=Emma&book=C%2B%2B&book=Emma
```

Inspect the input rules without running the command. `kin inputs` includes every loaded input declaration, so use `jq` to show only the three records defined in this file:

```sh
kin inputs bin/shelf-link.kin | jq '.[] | select(.file == "bin/shelf-link.kin") | {record, validationRoot, fields}'
```

`validationRoot` is `true` for `ReadingList` and `IndexedShelf` because `readBooks` calls `validate` directly on each type. It’s `false` for `ShelfBook` because it only appears as a nested input. The flag identifies calls the compiler checked. It doesn’t tell you which branch runs for a given command.

`ReadingList` references `ShelfBook` for `first` and `next`. `IndexedShelf` references the same record at `books[*]`, with a count of 1 to 8. Replace `*` with a numeric index when submitting a field, for example `books[0][author]`. Look under `ShelfBook` to see why only the author gets `TrimAscii`.

## Find request input checks

To see where Routes reads request JSON or validates fields without starting a server, list the checked calls with their one-based line and column:

```sh
kin inputs --no-dev --sites bin/feature-server.kin |
  jq -r '.[] | select(.kind == "request-json" or .kind == "fields") | "\(.file):\(.line):\(.column) \(.method) <\(.type)>"'
```

The two `BookInput` reads are in [feature-server](bin/feature-server.kin) and [BookPreview](src/Http/BookPreview.kin). [ReadingProgress](src/Http/ReadingProgress.kin) validates three actions in one call, so its type is a single union. The report includes shared code even when this listener never calls it. Follow each `fields` call back to its source to distinguish a query from a submitted form.

## Preview a public URL offline

The [url command](bin/url.kin) matches the encoded path against the demo’s GET routes. It makes no network request. Use public examples only: the command prints the full normalized link, including query values and the fragment.

```sh
kin build bin/url.kin
./build/url -- 'HTTPS://Books.Example:443/search?tag=a+b&flag&tag=tea%20%2B%20milk&empty=#results'
```

```text
GET /search -> search
https://books.example/search?tag=a%2Bb&flag&tag=tea%20%2B%20milk&empty=#results
```

`Query::parse` keeps both `tag` fields in order with `flag` between them. A literal `+` becomes `%2B`, while a space stays `%20`. A bare `flag` remains distinct from `empty=`. `Url::withQuery` keeps the fragment, which never affects routing. Invalid URLs or queries exit 1 without printing the input.

## Route an HTTP message offline

The [http command](bin/http.kin) validates a `Kin\Http\Request`, routes its encoded path in memory and prints the status and headers of a `Kin\Http\Response`. It never connects to the host or starts a server.

```sh
kin build bin/http.kin
./build/http -- GET 'https://books.example/books/?page=2'
# Status: 200
# X-Handler: books.index
# Cache-Control: no-store
./build/http -- DELETE 'https://books.example/books'
# Status: 405
# Allow: GET, HEAD, POST
./build/http -- GET 'https://books.example/missing'
# Status: 404
```

All three responses exit 0. Unlike a public link, a request URL cannot contain a fragment, even an empty `#`. Only POST, PUT and PATCH accept an optional text body after the URL. An empty argument still counts as a body. Invalid messages exit 1 without printing the URL or body.

The HTTP commands share [Kin’s path-first router setup](src/Http/Books.kin). They keep the original five paths and their single-slash aliases, and add book details, the latest book, a preview and a reading list. HEAD falls back to GET. The original batch demo still uses its exact path map.

| Request | Result |
| --- | --- |
| `GET /books/007` | `200`, `books.show`, with `007` as the plain-text body |
| `GET /books/latest` | `200`, `books.latest`, because the literal beats `{id}` |
| `PATCH /books/007` | `403` from [DenyBookPatch](src/Http/DenyBookPatch.kin) before the handler runs |
| `PATCH /books/latest` | `405`, `Allow: GET, HEAD`. Only the literal route participates in method selection. |

The [offline preview](bin/http.kin) declares two middleware rules in order:

```php
#[Provide(Middleware::class, [DenyBookPatch::class, NoStore::class], tag: 'books.stateless')]
```

`DenyBookPatch` runs first. A rejected PATCH never reaches [NoStore](src/Http/NoStore.kin), so the 403 has no cache header. Reverse the list and `NoStore` runs its `after` hook on that 403. A normal GET gets `Cache-Control: no-store` either way. The router handles 404 and 405 before either rule runs.

Inspect the wiring without starting a listener:

```sh
kin bindings bin/http.kin
kin bindings bin/client.kin
kin bindings bin/catalog-server.kin
kin bindings bin/signed-feed.kin
kin bindings bin/server.kin
```

The preview receives the list in the `PreviewRules` constructor. The [client](bin/client.kin) receives it through `Books::handle` in local mode. Both use script scope. To try an empty group offline, replace the preview’s member list with `[]` and rebuild. PATCH now reaches `books.update` and returns 200. Removing the declaration instead gives a missing-provider error.

## Render a reading list

Open `/shelf/new` to build a list with a [GET form](resources/views/books/builder.kin.html). Enter a title, optionally include the three sample books and choose **Preview list**. The URL holds the preview, so you can bookmark it. Nothing is saved on the server. Use public titles only.

`Request::formQuery()` reads `/shelf/new?title=C%2B%2B+%26+Tea&samples=yes` as `C++ & Tea` with samples selected. A raw `+` means a space here. The original `/shelf` route still uses `query()`, so `/shelf?book=A+B` displays `A+B`.

The [strict shelf form](src/Http/ShelfForm.kin) makes both fields optional. Only `title` uses `#[EmptyAsMissing]`, so `title=` works like an omitted title. An unchecked checkbox sends no `samples` field. When present, `#[Equals('yes')]` accepts only the exact decoded value `yes`. Bare keys, duplicate or unknown fields and invalid checkbox values return 400.

Open `/shelf` on the [loopback HTTPS server](#try-the-same-routes-over-loopback-https) for three sample books. To supply your own titles, use one `book` query field per title, for example `/shelf?book=Tea%20%26%20Milk&book=Volume%20%3C2%3E`. The page keeps their order. A bare or empty `book` returns 400.

The [shelf handler](src/Http/Shelf.kin) renders each title through a typed [book component](resources/views/components/book.kin.html). The [shelf view](resources/views/books/shelf.kin.html) passes its list and count to the [page layout](resources/views/layouts/app.kin.html). `Html::document` wraps the layout in a complete English page with a title, viewport and description. The shelf, builder and progress page each use a fixed `description:` so book titles and session data stay out of page metadata. `Response::html` sends UTF-8 HTML with `nosniff`. Rebuild after editing a template. Kin embeds all three in the binary, so the listener needs no file grant.

## Cache the public shelf for three seconds

The [public shelf](bin/public-shelf.kin) serves the three [sample titles](src/Http/Shelf.kin) in alphabetical order as JSON. This separate loopback listener needs no database, cookies or session. Every request sees the same list. Query fields never enter the cache key or the response.

```sh
kin permissions bin/public-shelf.kin
kin bindings bin/public-shelf.kin
kin build bin/public-shelf.kin
./build/public-shelf --allow-http-listen=127.0.0.1:18084 \
  --allow-http-cache-read=shelf@http://127.0.0.1:18084 \
  --allow-http-cache-write=shelf@http://127.0.0.1:18084
```

In a second terminal, run these commands together on a fresh listener:

```sh
shelf=http://127.0.0.1:18084/shelf/public
curl -i "$shelf"                 # X-Shelf-Cache: miss
curl -I "$shelf"                 # X-Shelf-Cache: hit
sleep 4
curl -i "$shelf"                 # X-Shelf-Cache: miss
```

`Cache<PublicShelf>` stores the sorted titles under `routes:shelf:v1:alphabetical`. A hit does not extend the three-second lifetime. If the listener cannot save a freshly computed list, it still serves the list with `X-Shelf-Cache: uncached`. The injected `NoStore` policy sets `Cache-Control: no-store` so clients always ask the listener. Stop it with Ctrl-C. Restarting clears its cache.

### Opt in to shared caching with Valkey

Keep `public-shelf` for local use. The separate [shared listener](bin/shared-shelf.kin) serves the same `GET` and `HEAD` requests on port 18085. Replicas can share the public titles for three seconds. They use `kin:routes_demo_shelf:v1:alphabetical` in Valkey. Choose a distinct cache name per environment and bump `cacheVersion` when the JSON format changes.

To build without a store or password, follow the [Blood package setup](#try-the-same-routes-over-loopback-https), then run `blood pkg add redis --caps Clock,Fs,Net,Random --dry-run` from the Kin compiler root. With Blood 0.0.30 the dry run caches the sources before it exits 3 with `authority approval required`. Leave the manifest unchanged. From the Routes root:

```sh
kin permissions bin/shared-shelf.kin
kin bindings bin/shared-shelf.kin
kin build bin/shared-shelf.kin
```

The example uses a reserved `.invalid` hostname and an illustrative secret name. For a development store, replace the hostname in the listener and the grant below, then rebuild. Supply `ROUTES_DEMO_VALKEY_PASSWORD` through the host’s secret manager for the default Valkey user. Only the variable name goes in the grant. Blood’s Redis client is experimental and verifies the TLS hostname against system trust roots.

```sh
./build/shared-shelf --allow-http-listen=127.0.0.1:18085 \
  --allow-http-cache-read=routes_demo_shelf@http://127.0.0.1:18085 \
  --allow-http-cache-write=routes_demo_shelf@http://127.0.0.1:18085 \
  --allow-http-valkey=routes_demo_shelf:v1:ROUTES_DEMO_VALKEY_PASSWORD@rediss://cache.example.invalid:6379
```

Try `curl -i http://127.0.0.1:18085/shelf/public`. A missing password or grant prevents startup. A failed read returns freshly sorted titles with `X-Shelf-Cache: uncached` and skips the write. Only a confirmed miss attempts a write. A failed write also returns `uncached`, without retrying or switching to a local cache.

## Preview a book without saving it

`POST /preview/books` reads a nonempty `title` from the body and ordered `tag` fields from the query. The [preview handler](src/Http/BookPreview.kin) never combines the two sources. The offline command accepts a content type after the body and prints only the response status and headers.

```sh
./build/http -- POST 'https://books.example/preview/books?title=ignored&tag=a+b&tag=tea' '{"title":"A Book"}' application/json
./build/http -- POST 'https://books.example/preview/books?tag=a+b&tag=tea' 'title=A+Book&tag=ignored' application/x-www-form-urlencoded
```

Both return 200. On the listener, both produce `{"title":"A Book","tags":["a+b","tea"]}`. A query `+` stays literal, while a form `+` becomes a space. A bare `tag` becomes `null` and `tag=` becomes an empty string.

Missing or duplicate titles, malformed fields and invalid UTF-8 return 400. The [form input](src/Http/PreviewForm.kin) uses `#[Input]` so unrelated body fields such as `tag` are ignored. JSON must match the [title-only record](src/Http/BookInput.kin). A body without a supported content type returns 415. Kin accepts an optional UTF-8 charset but rejects `+json` subtypes and extra parameters. The listener rejects bodies over 4,096 bytes with 413 before dispatch.

## Create a disposable WAL catalog

The offline shelf commands, live catalog and HTTPS editor each start with a fresh private directory. On Linux with Blood 0.0.30, run `blood pkg add bsqlite --caps Clock,Fs,Random,Stdio --dry-run` from the Kin compiler checkout first. From the Routes root, preview the [catalog migrations](database/migrations/catalog) without opening a database:

```sh
kin migrate plan catalog
```

The first migration creates `books` with `position` as its integer primary key and a nonunique title index. The second creates `feature_history`. The [third migration](database/migrations/catalog/0003_create_book_ratings.kin) adds optional catalog ratings without changing either earlier migration. Books with the same title can have different ratings because `foreignId` references `books.position`.

A unique index allows at most one rating per book. `stars` must be an integer from 1 through 5. External SQLite writers must enable `PRAGMA foreign_keys=ON` on each connection.

The [fourth migration](database/migrations/catalog/0004_add_event_type.kin) adds `event_type` to `feature_history`. Existing entries and new rows that omit the column read as `featured`. The HTTPS editor still inserts just the title. An explicit `NULL` fails because the column is required.

The [fifth migration](database/migrations/catalog/0005_index_featured_titles.kin) adds `books_featured_titles` on `featured DESC, title ASC, position ASC`. `Schema::desc('featured')` puts featured books first in the index. Within `featured = 1`, the remaining keys match `/shelf/titles` in order, including the position tie-breaker. The query still orders both keys explicitly.

The [sixth migration](database/migrations/catalog/0006_create_book_credits.kin) adds an optional byline per book. A unique index on `book_credits.book_position` keeps the shelf at one row per book. Deleting a book also deletes its credit and rating when present.

The [seventh migration](database/migrations/catalog/0007_create_reading_lists.kin) adds named reading lists. `Schema::stringId('code', maxBytes: 32)` requires a code of 1 to 32 UTF-8 bytes. `foreignStringId` gives `list_entries.list_code` the same limit. Deleting a list or a book removes its entries. Each deletion counts against a writer’s `maxChanges` limit, so deleting a book with a credit, a rating and one list entry costs four changes.

The [eighth migration](database/migrations/catalog/0008_create_book_tags.kin) adds `tags` and `book_tags`. A unique index on `(book_position, tag_code)` allows each tag once per book. The reverse index starts with `tag_code`. Deleting a book or tag removes its assignments, each counting as one more change. Reading lists still allow repeated books.

The [ninth migration](database/migrations/catalog/0009_add_tag_priority.kin) adds `priority` to each book-tag assignment. Existing assignments and new ones without an explicit priority start at zero. A positive priority highlights the tag on that book only.

The examples below call [new-catalog.py](examples/new-catalog.py) to create an empty `books.db` and enable write-ahead logging (WAL). The helper refuses an existing file. Use a new directory for each example.

1. `kin migrate status catalog` uses `--allow-sqlite-live-read` and lists all nine migrations as `pending`.
2. `kin migrate apply catalog` uses `--allow-sqlite-migrate` and reports all nine as `applied`. The servers and shelf commands never get this grant.
3. The helper runs `status` again, then inserts two books. *Pride & Prejudice* gets a Jane Austen byline and five stars. *The Secret Garden* starts without either detail. The helper creates four lists and adds both books to list `01` in reverse shelf order.

## Change, add or replace book tags

[book-tag](bin/book-tag.kin) changes one `(book position, tag code)` pair. The [assignment record](src/Catalog/Assignment.kin) carries the priority on both writes and reads.

Use [sync-tags](bin/sync-tags.kin) with `add` to add missing tags or `toggle` to switch selected tags on or off. Both leave unlisted tags alone. **Starting with the book position replaces the complete set of tags.** That detaches every omitted tag, so never use a single page of results as the replacement set. All three modes require 1 to 128 distinct, existing codes and both write and transaction-read grants.

For `toggle POSITION EXPECTED_JSON CODE ...`, pass a JSON array of the selected codes you saw attached, or `[]` if none were attached. Kin checks this `expectedAttached` list against current membership before changing anything. The guard does not compare priorities or detect changes that have already been reversed.

`Json::decode<List<String>>` checks `maxCount: 128` before inspecting individual codes. The expected list may be empty, but each code must be 1 to 32 UTF-8 bytes. `maxBytes: 32` applies after decoding escapes, so `é` and `\u00e9` both count as two bytes. Too many entries or an invalid code exits 2 before the transaction. A valid but stale selection exits 1 without changing any tags.

```sh
kin permissions bin/book-tag.kin
kin build bin/book-tag.kin
kin permissions bin/sync-tags.kin
kin build bin/sync-tags.kin
kin build bin/book-tags.kin
(
  set -eu
  catalog=$(mktemp -d /dev/shm/routes-assign.XXXXXXXX)
  trap 'rm -f "$catalog/books.db" "$catalog/books.db-wal" "$catalog/books.db-shm"; rmdir "$catalog"' EXIT
  python3 examples/new-catalog.py "$catalog"
  write="--allow-sqlite-write=catalog=$catalog/books.db"
  ./build/book-tag "$write" -- attach 1 garden 3
  ./build/book-tag "$write" -- priority 1 garden 5
  ./build/book-tag "$write" -- priority 1 garden 5
  ./build/book-tags --allow-sqlite-live-read=catalog="$catalog/books.db" --allow-sqlite-read-scope=catalog -- matching garden
  ./build/book-tag "$write" -- detach 1 garden
  ./build/book-tag "$write" -- detach 1 garden
  ./build/book-tag "$write" -- priority 1 garden 5
  ./build/sync-tags "$write" --allow-sqlite-transaction-read=catalog -- 1 classic garden
  ./build/sync-tags "$write" --allow-sqlite-transaction-read=catalog -- 1 garden classic
  ./build/sync-tags "$write" --allow-sqlite-transaction-read=catalog -- add 2 garden romance
  ./build/sync-tags "$write" --allow-sqlite-transaction-read=catalog -- add 2 garden romance
  ./build/sync-tags "$write" --allow-sqlite-transaction-read=catalog -- toggle 1 '["garden"]' garden romance
)
```

`priority` uses `updateExistingPivot` to edit an existing assignment. Both updates report `Assignments matched: 1`, even though only the first changes the priority from 3 to 5. The export shows `garden` at priority 5 on *Pride & Prejudice* and still at 1 on *The Secret Garden*.

The first `detach` removes only the first book’s assignment. The second reports `Assignments changed: 0`. The final `priority` reports `Assignments matched: 0` and does not recreate the assignment.

Omit the priority on `attach` to use the database default of zero. Both the book and tag must exist. Attaching an existing pair fails and leaves its priority unchanged.

The first sync reports `Attached: 1, detached: 1`. It keeps `classic` at priority 1, replaces `romance` with `garden` at priority 0 and leaves the second book alone. Reordering the codes reports `Attached: 0, detached: 0`. The transaction allows up to 128 current assignments and 256 changes, enough to replace all 128 in one commit.

On the second book, `add` keeps `garden` at priority 1, leaves the unlisted `classic` in place and adds `romance` at priority 0. It reports `Attached: 1, detached: 0`, then `Attached: 0, detached: 0` on repeat. `syncWithoutDetaching` checks only the requested pairs, so it also works on books that already have more than 128 tags.

The last command expects only `garden` among the two selected tags on book 1. It removes `garden`, adds `romance` at the default priority 0 and preserves the omitted `classic` at priority 1. Replaying the same command fails without undoing the toggle. If the outcome is uncertain, check the stored tags before deciding what to do. Refreshing the expectation and retrying could reverse a successful change.

## Set shared or individual tag priorities

[tag-priorities](bin/tag-priorities.kin) takes a mode and book position. Follow them with one integer priority and the tag codes, or use `pairs` followed by alternating codes and priorities. Both forms accept 1 to 128 distinct codes. Use `upsert` for a partial list. **`replace` detaches every unlisted tag on that book.**

```sh
kin permissions bin/tag-priorities.kin
kin build bin/tag-priorities.kin
(
  set -eu
  catalog=$(mktemp -d /dev/shm/routes-priorities.XXXXXXXX)
  trap 'rm -f "$catalog/books.db" "$catalog/books.db-wal" "$catalog/books.db-shm"; rmdir "$catalog"' EXIT
  python3 examples/new-catalog.py "$catalog"
  write="--allow-sqlite-write=catalog=$catalog/books.db"
  read="--allow-sqlite-transaction-read=catalog"
  ./build/tag-priorities "$write" "$read" -- upsert 1 5 classic garden
  ./build/tag-priorities "$write" "$read" -- upsert 1 5 classic garden
  ./build/tag-priorities "$write" "$read" -- replace 1 5 classic garden
  ./build/tag-priorities "$write" "$read" -- upsert 1 pairs classic 7 romance 2
  ./build/tag-priorities "$write" "$read" -- replace 1 pairs romance 2 classic 7
)
```

`upsertPivotValues` adds `garden`, sets `classic` to 5 and leaves `romance` at 2. The repeat reports `Attached: 0, matched: 2, detached: 0` because Kin’s `updated` count includes unchanged matches. `syncWithPivotValues` then matches the same two tags and detaches `romance`. Only replacement requires the current set to fit within 128 assignments.

`upsertPivots` then sets `classic` to 7 and adds `romance` at 2, keeping `garden` at 5. `syncPivots` receives the same pairs in reverse order and reports `Attached: 0, matched: 2, detached: 1`. It removes only `garden`. A duplicate code or a missing tag fails the entire transaction.

## Export books with shared tags

[book-tags](bin/book-tags.kin) uses `BelongsToMany` to read books and their tags in one snapshot. The first query orders books by position. The second follows `book_tags.book_position` and `book_tags.tag_code` to load tags in binary code order. An untagged book keeps an empty `tags` array.

`#[MaxBytes(32)]` gives the JSON `code` field the same UTF-8 byte limit as the catalog key. For example, 16 copies of `é` fit, but adding one ASCII letter exceeds the limit. JSON escapes count by their decoded value.

```sh
kin permissions bin/book-tags.kin
kin build bin/book-tags.kin
kin permissions bin/tag-highlights.kin
kin build bin/tag-highlights.kin
kin permissions bin/tag-summary.kin
kin build bin/tag-summary.kin
(
  set -eu
  catalog=$(mktemp -d /dev/shm/routes-tags.XXXXXXXX)
  trap 'rm -f "$catalog/books.db" "$catalog/books.db-wal" "$catalog/books.db-shm"; rmdir "$catalog"' EXIT
  python3 examples/new-catalog.py "$catalog"
  ./build/book-tags --allow-sqlite-live-read=catalog="$catalog/books.db" --allow-sqlite-read-scope=catalog
  ./build/book-tags --allow-sqlite-live-read=catalog="$catalog/books.db" --allow-sqlite-read-scope=catalog -- highlighted
  ./build/book-tags --allow-sqlite-live-read=catalog="$catalog/books.db" --allow-sqlite-read-scope=catalog -- matching classic
  ./build/book-tags --allow-sqlite-live-read=catalog="$catalog/books.db" --allow-sqlite-read-scope=catalog -- after 1
  ./build/book-tags --allow-sqlite-live-read=catalog="$catalog/books.db" --allow-sqlite-read-scope=catalog -- matching classic before 2
  ./build/tag-highlights --allow-sqlite-live-read=catalog="$catalog/books.db" -- with classic
  ./build/tag-highlights --allow-sqlite-live-read=catalog="$catalog/books.db" -- without classic
  ./build/tag-summary --allow-sqlite-live-read=catalog="$catalog/books.db"
)
```

The first command returns all assignments. `#[Pivot]` reads `assignment.priority` from `book_tags`, so the same `classic` tag has priority 1 on the first book and 0 on the second. The flat `Assignment` record only declares `priority` because the book and tag already expose `position` and `code`.

```json
[
  {"position":1,"title":"Pride & Prejudice","tags":[{"code":"classic","label":"Classics","assignment":{"priority":1}},{"code":"romance","label":"Romance","assignment":{"priority":2}}]},
  {"position":2,"title":"The Secret Garden","tags":[{"code":"classic","label":"Classics","assignment":{"priority":0}},{"code":"garden","label":"Gardens","assignment":{"priority":1}}]}
]
```

The second command keeps tags with a nonempty label and a positive assignment priority. `where` checks `tags.label`, while `wherePivot` checks `book_tags.priority`. `orderByPivotDesc` puts higher priorities first, then `orderBy` sorts by label. Kin breaks ties by tag code. Both books share `classic`, but only the first highlights it:

```json
[
  {"position":1,"title":"Pride & Prejudice","tags":[{"code":"romance","label":"Romance","assignment":{"priority":2}},{"code":"classic","label":"Classics","assignment":{"priority":1}}]},
  {"position":2,"title":"The Secret Garden","tags":[{"code":"garden","label":"Gardens","assignment":{"priority":1}}]}
]
```

The first two modes keep books with no matching tags. `book-tags -- matching classic` uses `withWhereHas` to select books and load their tags with the same filters. Only *Pride & Prejudice* highlights `classic`, and its `romance` tag stays out of the result:

```json
[{"position":1,"title":"Pride & Prejudice","tags":[{"code":"classic","label":"Classics","assignment":{"priority":1}}]}]
```

A missing tag cannot qualify a book. If a selected book also has a positive-priority assignment to a missing tag, the export fails. The same broken assignment on an omitted book or one with zero priority does not affect the result. All three modes allow 100 books and 900 matching assignments in total. Exceeding either limit fails the command without partial JSON.

To page through the full export or `matching TAG_CODE`, append `after` to start at the beginning or `before` to start at the end. Each page returns `items` with up to two books in position order. Pass the integer `resume` after the same direction to continue, keeping the same filter. Stop at `null`. In the sample, `after 1` returns only *The Secret Garden* and `matching classic before 2` returns only *Pride & Prejudice*.

Kin filters books before paging. Only the visible books count toward the page limit of 900 assignments combined. Each book gets its complete list of qualifying tags, including priorities. If the lists exceed the limit, the command fails without printing items or a cursor.

The two [tag-highlights](bin/tag-highlights.kin) commands filter the books themselves. `with classic` returns only *Pride & Prejudice*. `without classic` returns only *The Secret Garden*: its positive priority belongs to `garden`, not `classic`. The requested code, nonempty label and positive priority must all match the same assignment.

`whereHas` and `whereDoesntHave` each run a single query and return up to 100 books with just `position` and `title`. An assignment pointing to a missing tag never counts as a match. In contrast, `book-tags -- highlighted` fails if it needs to load a missing tag with positive priority.

The final command, [tag-summary](bin/tag-summary.kin), uses `withAggregate` to summarize up to 100 books without loading tag lists. `tagCount` counts all assigned tags that still exist. `topPriority` uses `maxPivot('priority')` on assignments with a positive priority and a nonempty tag label. A book with no highlights gets `null` for `topPriority`, even if it has tags.

```json
[
  {"position":1,"title":"Pride & Prejudice","tagCount":2,"topPriority":2},
  {"position":2,"title":"The Secret Garden","tagCount":2,"topPriority":1}
]
```

## Add a book and its first rating

[add-to-list](bin/add-to-list.kin) appends a book through `ReadingListRelation::Entries` (`HasMany`). An optional third argument creates the book’s first rating through `BookRelation::Rating` (`HasOne`). The rating belongs to the book across all lists. If the book already has a rating, the transaction rolls back the new list entry and keeps the original rating.

```sh
kin permissions bin/add-to-list.kin
kin build bin/add-to-list.kin
kin permissions bin/list-books.kin
kin build bin/list-books.kin
kin permissions bin/list-books-page.kin
kin build bin/list-books-page.kin
kin permissions bin/list-tag-page.kin
kin build bin/list-tag-page.kin
kin permissions bin/entries-by-title.kin
kin build bin/entries-by-title.kin
(
  set -eu
  catalog=$(mktemp -d /dev/shm/routes-entry.XXXXXXXX)
  trap 'rm -f "$catalog/books.db" "$catalog/books.db-wal" "$catalog/books.db-shm"; rmdir "$catalog"' EXIT
  python3 examples/new-catalog.py "$catalog"
  write="--allow-sqlite-write=catalog=$catalog/books.db"
  ./build/add-to-list "$write" -- A 2 4
  ./build/add-to-list "$write" -- A 1
  ./build/add-to-list "$write" -- A new 'A Room with a View'
  # Book position: 3, entry ID: 5
  live="--allow-sqlite-live-read=catalog=$catalog/books.db"
  ./build/list-books "$live" -- 01 A
  # [{"position":1,"title":"Pride & Prejudice"},{"position":2,"title":"The Secret Garden"},{"position":3,"title":"A Room with a View"}]
  ./build/list-books "$live"
  # []
  ./build/list-books-page "$live" -- after '["01","A"]'
  # {"items":[{"position":1,"title":"Pride & Prejudice"},{"position":2,"title":"The Secret Garden"}],"resume":2}
  ./build/list-books-page "$live" -- after '["01","A"]' 2
  # {"items":[{"position":3,"title":"A Room with a View"}],"resume":null}
  ./build/list-books-page "$live" -- before '["01","A"]'
  # {"items":[{"position":2,"title":"The Secret Garden"},{"position":3,"title":"A Room with a View"}],"resume":2}
  ./build/list-tag-page "$live" -- after A classic
  # {"items":[{"position":1,"title":"Pride & Prejudice","priority":1},{"position":2,"title":"The Secret Garden","priority":0}],"resume":2}
  ./build/list-tag-page "$live" -- after A classic 2
  # {"items":[{"position":3,"title":"A Room with a View","priority":null}],"resume":null}
  ./build/list-tag-page "$live" -- before A classic
  # {"items":[{"position":2,"title":"The Secret Garden","priority":0},{"position":3,"title":"A Room with a View","priority":null}],"resume":2}
  ./build/entries-by-title "$live" -- after
  # {"items":[{"title":"A Room with a View","entryId":5,"listCode":"A","position":3},{"title":"Pride & Prejudice","entryId":4,"listCode":"A","position":1}],"resume":["Pride & Prejudice","4"]}
  ./build/entries-by-title "$live" -- after 'Pride & Prejudice' 4
  ./build/entries-by-title "$live" -- before
)
```

The first command creates two rows: an entry for *The Secret Garden* on list `A` and a four-star rating. The second adds *Pride & Prejudice* without changing its five-star rating. Lists allow repeated entries, so running the second command again adds another copy.

`LIST_CODE new TITLE` creates an unfeatured book and adds it to the list. Each call creates a distinct book, even if the title already exists. The transaction uses `insertGetId` with `column: 'position'` for the book, then passes that position to `ReadingListRelation::Entries->create` and gets the entry’s `id` back. It needs only the existing write grant. The command prints both IDs after commit. If the list doesn’t exist, SQLite rolls back the book too.

[list-books](bin/list-books.kin) combines up to 256 list codes in shelf order. Lists `01` and `A` share two books, so their five entries produce three books. `distinct()` compares the projected position and title. Repeating a book within a list or across lists returns it once, while different positions with the same title stay separate. The command fails without partial output above 100 distinct books. With no codes, `whereIn` matches nothing.

[list-books-page](bin/list-books-page.kin) reads two distinct books at a time. Pass `after` to start at the lowest position or `before` to start at the highest. Keep the direction and JSON array unchanged and pass `resume` as the last argument until it’s `null`. Both directions display each page in ascending order. The array accepts up to 255 codes, leaving one binding for the cursor.

The cursor uses `books.position` because it identifies a book across all matching entries. Kin checks for another distinct book before returning a cursor. If the lists only contain repeated entries for two books, the first page is full and `resume` is `null`.

### Check one tag across a reading list

[list-tag-page](bin/list-tag-page.kin) takes `after|before LIST_CODE TAG_CODE [POSITION]`. Keep the list and tag fixed as you follow `resume`. A priority of `0` means the book has the tag without a highlight. `null` means the book has no assignment for that tag, even if it has other tags.

`lookup` follows the indexed `list_entries.book_position` to `books.position`. The `leftJoin` matches that position to `book_tags.book_position`, and `onValue` fixes `book_tags.tag_code`. Together they cover the unique `book_tag_pair` index, so each book has at most one matching priority. Putting the tag in `where` would drop books without that tag.

### Page through entries by book title

[entries-by-title](bin/entries-by-title.kin) sorts all reading-list entries by `books.title` in binary order, then by `list_entries.id` from highest to lowest. Each addition keeps its own entry ID, even when the same book appears twice. In the example, the first page ends at *Pride & Prejudice* on list `A` (entry 4). The next starts with the same book on list `01` (entry 2).

Start with `after` for the first page or `before` for the last. Keep the direction and pass both `resume` values as separate arguments, quoting the title. Stop at `[]`. Each page keeps the same title and ID ordering in either direction. Each call reads a fresh snapshot, so renaming a book between calls can move its entries across the cursor.

## Look up a reading list by code

The [reading-list command](bin/reading-list.kin) follows two typed relationships in one query. `ReadingListRelation::Entries` uses `HasMany` because several entries can share a list code. `ListEntryRelation::Book` uses `BelongsTo` because each entry references one book by position. `kin permissions` shows both cases and the columns Kin checked against the migrations.

Codes match byte for byte. Three lists share the name Weekend: `01`, `1` and `a`. Only `01` has books.

```sh
kin permissions bin/reading-list.kin
kin build bin/reading-list.kin
kin build bin/reading-lists.kin
kin permissions bin/list-membership.kin
kin build bin/list-membership.kin
kin permissions bin/list-counts.kin
kin build bin/list-counts.kin
kin permissions bin/list-ranges.kin
kin build bin/list-ranges.kin
kin permissions bin/list-manifest.kin
kin build bin/list-manifest.kin
kin permissions bin/list-titles.kin
kin build bin/list-titles.kin
kin permissions bin/recent-entries.kin
kin build bin/recent-entries.kin
(
  set -eu
  catalog=$(mktemp -d /dev/shm/routes-list.XXXXXXXX)
  trap 'rm -f "$catalog/books.db" "$catalog/books.db-wal" "$catalog/books.db-shm"; rmdir "$catalog"' EXIT
  python3 examples/new-catalog.py "$catalog"
  live="--allow-sqlite-live-read=catalog=$catalog/books.db"
  ./build/reading-list "$live" -- 01
  # [{"name":"Weekend","title":"The Secret Garden"},{"name":"Weekend","title":"Pride & Prejudice"}]

  ./build/reading-lists "$live" -- code after
  # {"items":[{"code":"01","name":"Weekend"},{"code":"1","name":"Weekend"}],"resume":["1"]}
  ./build/reading-lists "$live" -- code after 1
  # {"items":[{"code":"A","name":"Classics"},{"code":"a","name":"Weekend"}],"resume":[]}

  ./build/reading-lists "$live" -- name before
  # {"items":[{"code":"1","name":"Weekend"},{"code":"a","name":"Weekend"}],"resume":["Weekend","1"]}
  ./build/reading-lists "$live" -- name before Weekend 1
  # {"items":[{"code":"A","name":"Classics"},{"code":"01","name":"Weekend"}],"resume":[]}

  ./build/list-membership "$live" -- 2
  ./build/list-membership "$live" -- 2 01
  # [{"code":"01","name":"Weekend","total":2,"containsBook":true}]
  ./build/list-counts "$live" -- 2
  ./build/list-counts "$live" -- 2 ranked
  # [{"code":"01","name":"Weekend","total":2,"matching":1}]
  ./build/list-ranges "$live"
  ./build/list-manifest "$live" --allow-sqlite-read-scope=catalog
  ./build/list-manifest "$live" --allow-sqlite-read-scope=catalog -- 2
  ./build/list-manifest "$live" --allow-sqlite-read-scope=catalog -- containing 2
  # [{"code":"01","name":"Weekend","entries":[{"book_position":2}]}]
  ./build/list-manifest "$live" --allow-sqlite-read-scope=catalog -- after
  ./build/list-manifest "$live" --allow-sqlite-read-scope=catalog -- after Weekend 01
  ./build/list-manifest "$live" --allow-sqlite-read-scope=catalog -- before
  ./build/list-manifest "$live" --allow-sqlite-read-scope=catalog -- before Weekend 1
  ./build/list-titles "$live" --allow-sqlite-read-scope=catalog
  ./build/recent-entries "$live" --allow-sqlite-read-scope=catalog
)
```

`reading-list` returns books in `list_entries.id` order, so a book can appear more than once. The joined query fails without partial output above 100 entries.

For an imported catalog where `list_code` is indexed text without a foreign key, start from the entries instead. This alternative to the `reading-list` query uses `lookup` for the imported code and keeps the foreign-key join for the book:

```php
readonly $entries = Sqlite::liveAll<ReadingEntry>('catalog', Query::table('list_entries')
    ->lookup('reading_lists', 'list_entries.list_code', 'reading_lists.code')
    ->join('books', 'list_entries.book_position', 'books.position')
    ->where('reading_lists.code', $code)->orderBy('list_entries.id')
    ->select(name: 'reading_lists.name', title: 'books.title'), maxRows: 100);
```

`entries_by_list` starts with `list_code`, and `reading_lists.code` is a text primary key. An unknown code drops out of the result. `A` and `a` stay distinct. The demo catalog enforces both references, so the shipped command keeps its two relationship joins.

The plural [reading-lists command](bin/reading-lists.kin) pages through the directory two lists at a time. Choose `code` or `name`, then `after` to start at the beginning or `before` to start at the end. Keep both arguments and append each `resume` value as a separate argument for the next call. Stop at `[]`. Even when walking backward, each page stays in ascending order.

In code order, `livePage` uses the string primary key directly. The forward `StringPage` gives the last visible code as `next` when more rows follow. In name order, `StringIdCursor<String>` pairs the name with the exact code so ties can span pages. Backward pages use `previous` from the first visible row when earlier rows exist.

### Check which lists contain a book

Pass a book position to [list-membership](bin/list-membership.kin). `withExists` checks whether each list has any entries and whether at least one matches the book. For book 2, the sample returns:

```json
[
  {"code":"A","name":"Classics","hasEntries":false,"containsBook":false},
  {"code":"01","name":"Weekend","hasEntries":true,"containsBook":true},
  {"code":"1","name":"Weekend","hasEntries":false,"containsBook":false},
  {"code":"a","name":"Weekend","hasEntries":false,"containsBook":false}
]
```

Append a list code to check just that list. `withAggregate` pairs `count()` with `exists()` so you get the total number of entries and the same `containsBook` flag. An empty list returns zero and `false`. An unknown code returns `[]`. Both modes use one live read. The directory allows up to 100 lists; the single-list lookup works even in larger directories.

### Count a book’s appearances in each list

Pass a book position to [list-counts](bin/list-counts.kin). For book 2, the sample catalog returns:

```json
[
  {"code":"A","name":"Classics","total":0,"matching":0},
  {"code":"01","name":"Weekend","total":2,"matching":1},
  {"code":"1","name":"Weekend","total":0,"matching":0},
  {"code":"a","name":"Weekend","total":0,"matching":0}
]
```

`withCount` uses `ReadingListRelation::Entries` twice in one live read. `total` counts every entry. `matching` counts only entries for the requested book, including repeats. An unknown position leaves totals unchanged and gives zero matches on every list.

Append `ranked` to see only lists containing that book, most appearances first. After `withCount`, `having('matching', '>', 0)` removes zero matches. `orderByDesc('matching')->orderBy('code')` breaks ties by the list’s unique code in binary order. `total` still counts all entries. An unknown book returns `[]` in this mode.

The 100-list limit applies after filtering. A 101st qualifying list fails the command without partial JSON, so `ranked` never silently truncates the result. Both modes need only the live read grant. `kin permissions` shows both counts under `relationshipCounts` and the ranked query’s `having` and `orderBy` clauses.

### Find the shelf positions each list spans

[list-ranges](bin/list-ranges.kin) uses `withAggregate` to find the lowest and highest `book_position` in each list. List `01` adds book 2 before book 1, but its range still runs from 1 to 2:

```json
[
  {"code":"A","name":"Classics","minPosition":null,"maxPosition":null},
  {"code":"01","name":"Weekend","minPosition":1,"maxPosition":2},
  {"code":"1","name":"Weekend","minPosition":null,"maxPosition":null},
  {"code":"a","name":"Weekend","minPosition":null,"maxPosition":null}
]
```

An empty list has two `null` values. A list containing only one book has equal endpoints, even if that book appears several times. The same live read grant and 100-list limit apply. `kin permissions` shows both operations and their source column under `relationshipAggregates`.

### Export every list, including empty ones

The [list manifest](bin/list-manifest.kin) uses `with(entries: ReadingListRelation::Entries, maxRows: 900)` inside `readTransaction`. It reads up to 100 lists by name, breaking ties by code. One more query loads their entries in entry ID order from the same snapshot. The manifest uses the [same relationship](src/Catalog/ReadingListRelation.kin) as `reading-list`, but keeps one JSON object per list, even when it has no books.

```json
[
  {"code":"A","name":"Classics","entries":[]},
  {"code":"01","name":"Weekend","entries":[{"book_position":2},{"book_position":1}]},
  {"code":"1","name":"Weekend","entries":[]},
  {"code":"a","name":"Weekend","entries":[]}
]
```

Append `-- 2` to see where book 2 appears. `ReadingListRelation::Entries->where('book_position', $position)` filters only the entries. List `01` keeps `[{"book_position":2}]` and the other three lists keep `[]`. Repeated appearances stay in the result. If no entry matches, every list still appears with `entries: []`.

Use `-- containing 2` to omit lists without book 2. `withWhereHas` applies the same filter to both queries in one snapshot. Only list `01` appears in the sample, with its entry for book 2. If the book appears twice in a list, both entries appear under that one list. If no lists match, the command returns `[]`.

The export allows up to 100 selected lists and 900 matching entries **in total**. Exceeding either limit fails the command without partial output. If no lists qualify, Kin skips the entry query.

### Page through lists with their entries

Instead of a book position, pass `after` or `before` to read two lists at a time. The first `after` page returns:

```json
{"items":[{"code":"A","name":"Classics","entries":[]},{"code":"01","name":"Weekend","entries":[{"book_position":2},{"book_position":1}]}],"resume":["Weekend","01"]}
```

Keep the direction and pass both `resume` values as separate arguments until `resume` is empty. The code distinguishes lists named Weekend. Each call takes a fresh snapshot, so a rename between calls can move a list across the cursor.

`$tx->page` with a final `->with(...)` loads entries only for visible lists. Two lists leave room for 998 entries in the 1,000-row transaction budget. A 999th entry on the page fails the command without partial output. Kin checks for another list without charging its row or bytes to this page or fetching its entries.

### Export lists with book titles and featured status

[list-titles](bin/list-titles.kin) nests `->with(book: ListEntryRelation::Book, maxRows: 200)` on `ReadingListRelation::Entries`. It uses the same two relationships as `reading-list` and keeps empty lists. The sample catalog returns:

```json
[
  {"code":"A","name":"Classics","books":[]},
  {"code":"01","name":"Weekend","books":[
    {"position":2,"title":"The Secret Garden","featured":false},
    {"position":1,"title":"Pride & Prejudice","featured":true}
  ]},
  {"code":"1","name":"Weekend","books":[]},
  {"code":"a","name":"Weekend","books":[]}
]
```

Kin reads up to 100 lists, 256 entries and 200 distinct books in at most three queries within one snapshot. A shared book counts once toward the book limit and appears at every matching entry in entry ID order. Exceeding any limit fails the export without partial JSON. `kin permissions` shows the nested path `entries.book`.

### See the last ten additions across lists

[recent-entries](bin/recent-entries.kin) takes the ten highest entry IDs and prints them in ascending order. Each entry shows its list and book, so lists with the same name stay distinguishable. The sample catalog returns:

```json
[
  {"id":1,"readingList":{"code":"01","name":"Weekend"},"book":{"position":2,"title":"The Secret Garden"}},
  {"id":2,"readingList":{"code":"01","name":"Weekend"},"book":{"position":1,"title":"Pride & Prejudice"}}
]
```

The command chains two `with` calls on `list_entries`. One follows `list_code` to `reading_lists.code`, the other follows `book_position` to `books.position`. Each reads only the distinct keys on the visible page, in the same snapshot. Repeated additions keep their own IDs. An empty page returns `[]` without reading either related table. If either lookup fails, the command prints no partial JSON.

## Find first and later copies of a title

[title-copies](bin/title-copies.kin) shows which shelf positions make a title ambiguous. `first` returns the lowest position for each exact title, including singletons. `later` returns each remaining copy once, even if several earlier copies match. Each mode returns at most 100 books in position order and fails without partial output above that limit.

```sh
kin permissions bin/title-copies.kin
kin build bin/title-copies.kin
kin permissions bin/ratings-page.kin
kin build bin/ratings-page.kin
(
  set -eu
  catalog=$(mktemp -d /dev/shm/routes-copies.XXXXXXXX)
  trap 'rm -f "$catalog/books.db" "$catalog/books.db-wal" "$catalog/books.db-shm"; rmdir "$catalog"' EXIT
  python3 examples/new-catalog.py "$catalog"
  python3 -c 'import sqlite3, sys; db = sqlite3.connect(sys.argv[1]); db.execute("INSERT INTO books SELECT 3, title, 1 FROM books WHERE position = 2"); db.commit()' "$catalog/books.db"
  live="--allow-sqlite-live-read=catalog=$catalog/books.db"
  ./build/title-copies "$live" -- first
  # [{"position":1,"title":"Pride & Prejudice"},{"position":2,"title":"The Secret Garden"}]
  ./build/title-copies "$live" -- later
  # [{"position":3,"title":"The Secret Garden"}]
  ./build/ratings-page "$live" -- after
  # {"items":[{"position":1,"title":"Pride & Prejudice","stars":5},{"position":2,"title":"The Secret Garden","stars":null}],"resume":["unrated","2"]}
  ./build/ratings-page "$live" -- after unrated 2
  # {"items":[{"position":3,"title":"The Secret Garden","stars":null}],"resume":[]}
  ./build/ratings-page "$live" -- before
  ./build/ratings-page "$live" -- before unrated 2
)
```

For position 2, position 1 is earlier and position 3 has the same title. Neither satisfies both conditions, so position 2 stays in `first`. `whereExists` requires one row with both an equal title (indexed by `books_title`) and a lower position. `whereNotExists` selects the opposite set.

### Page through ratings with unrated books last

[ratings-page](bin/ratings-page.kin) keeps every copy with a `leftJoin`. It sorts by `book_ratings.stars` descending with `nulls: Nulls::Last`, then by `books.position` ascending. Each page keeps that order, even when `before` starts at the end.

Pass both `resume` strings as separate arguments until the array is empty. A rating is `1` through `5` or `unrated`. Omitting the pair starts a traversal. Passing `unrated 2` builds `new Cursor<?Int>(null, 2)`: `after` returns the remaining unrated copy at position 3, while `before` returns the five-star book at position 1.

## Edit the featured shelf offline

The [featured command](bin/featured.kin) uses `Sqlite::liveAll<ShelfEntry>` to list up to 100 committed books in shelf order. Each run sees a fresh snapshot, so the example below shows `1. Pride & Prejudice (5/5)` before the swap and `2. The Secret Garden (unrated)` afterward. An empty shelf prints `No featured books`.

`leftJoin` keeps books without ratings. The final `select` maps `books.position`, `books.title` and `book_ratings.stars` to `ShelfEntry`. Its `stars` field is nullable even though every stored rating requires a value. Kin checks the foreign key and fields against the [catalog migrations](database/migrations/catalog) at compile time. The [HTTPS startup snapshot](bin/server.kin) still reads only titles from `books`.

Give this command only `--allow-sqlite-live-read=catalog=PATH`. It cannot change rows, but SQLite may need write access for locking and shared memory. Use the HTTPS server’s standalone snapshot when the files must be read-only.

The [shelf report](bin/shelf-report.kin) adds `--allow-sqlite-read-scope=catalog` to that live grant. It lists featured and available books, then uses `join` to show available books with at least four stars, highest rating first and shelf position first within ties. If any list exceeds 100 books, the command exits 1 without printing a partial report.

`Featured without five stars` uses `leftJoin` to match ratings by book position. `whereAnyOf` keeps copies with no rating row or a rating other than five stars. The `books.featured = 1` filter sits outside the group, so neither branch admits an available copy. A five-star rating on another copy of the same title doesn't hide a featured copy that needs review.

`Available picks missing a byline` lists books to credit before featuring them, in shelf order. `whereHas(BookRelation::Rating->where('stars', '>=', 4))` keeps available books rated four or five stars. `whereDoesntHave(BookRelation::Credit)` excludes books with a credit at the same position. A credit for another copy of the same title doesn't count.

`Available by rating` groups rated, available books by stars and counts books in each group. For example, `5/5: 3, 2/5: 1, 4/5: 1` means three five-star books and one each at two and four stars. `orderByDesc('books')` puts the largest groups first. Kin breaks ties by ascending star value. `maxRows: 5` limits groups, not books, because the catalog allows ratings from 1 to 5. With no rated books available, the line shows `none`.

`Available without ratings` counts available books that still need a rating. `$tx->scalar` uses `leftJoin` and `whereNull('book_ratings.book_position')` to keep only books with no matching rating. `count()` counts those rows, including books with duplicate titles. Counting the missing column instead would always give zero.

Check `Duplicate titles` before editing a book by title. The report groups the whole catalog by exact title, then `having('copies', '>=', 2)` keeps only titles with multiple copies. A featured copy and an available copy count together. The most frequent titles come first, with ties in binary title order. All eight reads share one `Sqlite::readTransaction`, so the counts and lists see the same committed shelf.

Both commands need `book_ratings` from migration 3. The report also needs `book_credits` from migration 6. Each table has a unique index on `book_position`, so both relationships are `HasOne`. Kin checks both in one statement without loading the rating or credit records. `kin permissions` shows the keys and comparison under `relationshipFilters` without the bound values. No extra grants are needed.

The [swap-feature command](bin/swap-feature.kin) takes a featured title and its replacement. Both updates share one `Sqlite::transaction` with `maxChanges: 2`, including cascades. Each must match exactly one book. If the replacement is missing or already featured, the first book stays featured. Only the outer `Ok` confirms the swap.

Kin checks both `$tx->execute(Query::table(...))` updates and both reads against the catalog migrations. The transaction sets the change limit once for the whole swap. Before committing, `$tx->one<FeaturedBook>` checks that the replacement is now featured and `$tx->all<FeaturedBook>` reads the updated shelf in position order. An ambiguous replacement or more than 100 featured rows rolls back both changes.

`feature` and `swap-feature` use `--allow-sqlite-write=catalog=PATH`. Only `swap-feature` also needs `--allow-sqlite-transaction-read=catalog` to read pending changes.

The example swaps *Pride & Prejudice* for *The Secret Garden* and prints `Books updated: 2` and `Featured: The Secret Garden` after commit. The write-only [feature command](bin/feature.kin) adds *Pride & Prejudice* back with `Query::table('books')->where('title', $title)->where('featured', 0)->update(featured: 1)`. Kin checks both filters and the assignment against the catalog migrations. The command prints `Books newly featured: 1`, then `Books newly featured: 0` on repeat. If two unfeatured books share the title, `maxChanges: 1` rolls back the update.

Complete the [catalog setup](#create-a-disposable-wal-catalog) first, then run:

```sh
kin permissions bin/featured.kin
kin build bin/featured.kin
kin permissions bin/shelf-report.kin
kin build bin/shelf-report.kin
kin permissions bin/swap-feature.kin
kin build bin/swap-feature.kin
kin permissions bin/feature.kin
kin build bin/feature.kin
(
  set -eu
  editor=$(mktemp -d /dev/shm/routes-editor.XXXXXXXX)
  trap 'rm -f "$editor/books.db" "$editor/books.db-wal" "$editor/books.db-shm"; rmdir "$editor"' EXIT
  python3 examples/new-catalog.py "$editor"
  live="--allow-sqlite-live-read=catalog=$editor/books.db"
  grant="--allow-sqlite-write=catalog=$editor/books.db"
  ./build/featured "$live"
  ./build/swap-feature "$grant" --allow-sqlite-transaction-read=catalog \
    -- 'Pride & Prejudice' 'The Secret Garden'
  ./build/featured "$live"
  ./build/shelf-report "$live" --allow-sqlite-read-scope=catalog
  # Featured (1): The Secret Garden
  # Featured without five stars (1): The Secret Garden
  # Available (1): Pride & Prejudice
  # Available with 4+ stars (1): Pride & Prejudice
  # Available picks missing a byline (0): none
  # Available by rating: 5/5: 1
  # Available without ratings: 0
  # Duplicate titles: none
  ./build/feature "$grant" -- 'Pride & Prejudice'
  ./build/feature "$grant" -- 'Pride & Prejudice'
)
```

If a statement fails, Kin rolls back the transaction even if the closure handles the error and returns `Ok`. Neither command retries automatically. If either reports an unknown commit outcome, check the stored state before retrying.

## Serve the live catalog over loopback HTTP

The stateless [catalog server](bin/catalog-server.kin) uses `dispatchRead` to query the [disposable WAL catalog](#create-a-disposable-wal-catalog) on each matching book request. Kin checks the `Query::table` reads against the `catalog` migrations at build time. `liveOne` and `liveAll` return only featured titles and positions. Other local processes can reach this unauthenticated listener, so use sample data only.

The catalog and [signed feed](bin/signed-feed.kin) declare the same `books.stateless` group as the offline preview. Kin supplies the handler’s trailing `#[Tag('books.stateless')] List<Middleware> $rules` on each request, even on a reused connection. Database and cursor handles stay explicit and require their own grants. Compare `kin bindings bin/catalog-server.kin` with `kin permissions bin/catalog-server.kin` to see the distinction.

Both read-only listeners set `reuseReaders: true`. With `maxHandlers: 2`, each listener opens two private SQLite readers before binding its port. If either open fails, the listener exits 1 without serving requests, including `/health`. `kin permissions` reports `maxReaders: 2` without requiring another grant.

Only the connections survive between requests. Each independent read sees a fresh snapshot, while the two queries in `/report/{title}` share one snapshot. Kin discards a reader after a failed database operation or aborted transaction. Shutdown closes the readers after active work finishes.

The [session server](bin/server.kin) requests a single `#[Inject] Middleware $policy` instead:

```php
#[Provide(Middleware::class, SessionBookPolicy::class)]
#[Provide(Middleware::class, DenyBookPatch::class, when: SessionBookPolicy::class)]
```

The handler receives [SessionBookPolicy](src/Http/SessionBookPolicy.kin). Only its constructor receives `DenyBookPatch`. Kin sets `Cache-Control: no-store` on every session response, so this listener skips `NoStore`.

`GET /shelf` pages through featured books even when `/featured` exceeds its 100-book limit. Start without a cursor. `$db->livePage` returns up to 25 `items` in ascending `position` order. Pass the response’s `next` integer as `?after=` to resume strictly after that position. Stop when `next` is `null`, even on a full page. Zero and negative positions are valid. Invalid, repeated or unknown parameters return 400.

`GET /shelf/titles` orders the same books by title in binary UTF-8 order, then by ascending `position`. Its `next` is `null` or a JSON object such as `{"position":7,"title":"Twin"}`. Send the whole object as a percent-encoded `after` parameter. The server rebuilds a `Cursor<String>` from the title and position, so the next page includes later copies of *Twin* before moving to the next title.

For the last page of either route, start with `?before=null`. The server passes `before: null` to `livePage` and returns `items` and `previous`. Send `previous` back as `before` to get the nearest 25 books strictly before that cursor. Stop when `previous` is `null`. Pages arrive from last to first, but the books on each page stay in ascending order.

The catalog and signed feed share [PageInput](src/Http/PageInput.kin). Its `#[AtMostOne('before', 'after', group: 'pagination')]` rule allows the first page without a cursor and rejects both directions together. Bare, empty, repeated or unknown keys also return 400. The handlers still decode the cursor or verify its signature for the requested direction before reading books.

`position` is the projected `Schema::id` from the first migration. Both routes reapply the featured filter to a fresh snapshot. Changes behind the cursor can be missed, and renaming a book between title pages can skip or repeat it. `kin permissions` reports `maxRows: 25` and `maxLookaheadRows: 1` separately. Neither cursor needs a new grant.

For shareable links, start at `/browse` or `/browse/titles`. These routes return the same JSON as the shelf routes, but accept only `CursorToken` values for `after` and `before`. Follow the path inside the HTTP `Link` header, for example `</browse?after=MTppOjI1>; rel=next`. To walk backward, start at `/shelf?before=null` or `/shelf/titles?before=null` and follow `rel=prev`. A null cursor produces no link. If a title cursor exceeds 1,024 UTF-8 bytes of title text, the raw JSON cursor remains available for `/shelf/titles` and the server omits the link rather than truncating it.

**Tokens are readable and unsigned.** They contain only public positions and, for title order, public titles. A client can edit the starting point, but every query still requires the listener’s grants and filters for featured books. Bare, empty, mixed, repeated, malformed, oversized or wrong-type tokens return 400.

`GET /shelf/details` lists up to 100 featured books in position order. Two `leftJoin` calls match credits and ratings independently by `books.position`, so copies with the same title keep their own details. Missing values appear as JSON `null`. For example, featuring *The Secret Garden* adds `{"position":2,"title":"The Secret Garden","byline":null,"stars":null}`. `kin permissions` shows both joins under one `liveAll` statement with no extra grant.

`GET /report/{title}` returns the selected featured book as `book` and the remaining featured books in shelf order as `others`. Both queries run inside one `$db->readTransaction`, so a concurrent swap cannot mix two revisions. Missing and unfeatured titles return 404.

The [catalog server](bin/catalog-server.kin) also checks these bounds when encoding JSON: at most 25 items per page, at most 99 other books per report and 1 to 5 stars for a rated book. An unrated book still returns `null` for `stars`.

Use the [Blood package setup below](#try-the-same-routes-over-loopback-https) first. The live grant selects the file. Both HTTP database grants bind `catalog` to the exact scheme, address and port. The listener needs the HTTP scope grant at startup because it serves the report. The offline `--allow-sqlite-read-scope` grant cannot replace it. This listener has no session or write grant.

```sh
kin permissions bin/catalog-server.kin
kin build bin/catalog-server.kin
(
  set -eu
  catalog=$(mktemp -d /dev/shm/routes-catalog.XXXXXXXX)
  trap 'rm -f "$catalog/books.db" "$catalog/books.db-wal" "$catalog/books.db-shm"; rmdir "$catalog"' EXIT
  python3 examples/new-catalog.py "$catalog"
  ./build/catalog-server --allow-http-listen=127.0.0.1:18081 \
    --allow-sqlite-live-read="catalog=$catalog/books.db" \
    --allow-http-sqlite-read=catalog@http://127.0.0.1:18081 \
    --allow-http-sqlite-read-scope=catalog@http://127.0.0.1:18081
)
```

In a second terminal, try these requests. Stop the server with Ctrl-C in the first terminal.

```sh
base=http://127.0.0.1:18081
curl -i "$base/health"                       # 204, no query
curl -i "$base/browse"                       # Link: rel=next when more books follow
curl -i "$base/browse/titles"                # same links with title and position encoded together
curl -i "$base/shelf"                        # 200, items and next
curl -i "$base/shelf/details"                # 200, Pride & Prejudice by Jane Austen, 5 stars
curl -i "$base/shelf/titles"                 # 200, title order with position as the tie-breaker
curl -i "$base/shelf/titles?before=null"     # 200, last page and previous
curl -i "$base/featured"                     # 200, up to 100 books in position order
curl -i "$base/featured/Pride%20%26%20Prejudice"  # 200, one book
curl -i "$base/report/Pride%20%26%20Prejudice"    # 200, book and an empty others list
curl -i "$base/featured/The%20Secret%20Garden"   # 404, not featured
curl -i -X POST "$base/featured"             # 405, Allow: GET, HEAD
```

To follow every page, send `next` back unchanged. Set `backward = True` to start at the end and follow `previous` instead. Use `/shelf/titles` for title order or `/shelf` for position order. Encode spaces as `%20` because the server treats `+` as a literal plus sign.

```sh
python3 - <<'PY'
import json, urllib.parse, urllib.request
url = 'http://127.0.0.1:18081/shelf/titles'
backward = False
parameter, link = ('before', 'previous') if backward else ('after', 'next')
query = '?before=null' if backward else ''
while True:
    with urllib.request.urlopen(url + query) as response:
        page = json.load(response)
    for book in page['items']:
        print(book['position'], book['title'])
    cursor = page[link]
    if cursor is None:
        break
    query = '?' + parameter + '=' + urllib.parse.quote(json.dumps(cursor), safe='')
PY
```

Each request sees committed data without restarting. A busy reader returns 503. Other read errors, including duplicate matches for one title or a list or report exceeding 100 featured books, return 500 without partial results.

## Follow signed links over loopback HTTPS

The [signed feed](bin/signed-feed.kin) serves two featured books per page. Follow the paths in the `Link` header: `rel=next` moves forward and `rel=prev` moves back. Only `GET /featured` (`books.feed`) receives the signing and verification handles. Each link binds the position to that route, direction, `position.asc.v1` purpose and `featured=1` filter. Invalid or unsigned cursors return 400 before the database read.

The feed [reuses two SQLite readers](#serve-the-live-catalog-over-loopback-http). Following a signed link reads the current featured books, even if the list changed since the previous page.

**A signature does not hide the position or grant access.** The feed is public and reapplies the featured filter on every page. Links have no expiry. Reusing a key keeps bookmarks valid across restarts; this example generates a fresh key on each run. The key is separate from the TLS identity and never goes in the URL or command arguments.

Follow the [Blood package setup and TLS precautions below](#try-the-same-routes-over-loopback-https). Run this example on Linux without shell tracing. It creates a disposable catalog and adds two featured books so the first page has a next link.

```sh
kin permissions bin/signed-feed.kin
kin build bin/signed-feed.kin
(
  set -eu
  feed=$(mktemp -d /dev/shm/routes-feed.XXXXXXXX)
  trap 'rm -f "$feed/books.db" "$feed/books.db-wal" "$feed/books.db-shm" "$feed/routes.key" "$feed/routes.pem"; rmdir "$feed"' EXIT
  openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 \
    -nodes -x509 -days 1 -subj /CN=routes -addext 'subjectAltName=IP:127.0.0.1' \
    -addext 'basicConstraints=critical,CA:FALSE' -addext 'extendedKeyUsage=serverAuth' \
    -keyout "$feed/routes.key" -out "$feed/routes.pem"
  chmod 600 "$feed/routes.key"
  python3 examples/new-catalog.py "$feed"
  python3 - "$feed/books.db" <<'PY'
import sqlite3, sys
with sqlite3.connect(sys.argv[1]) as db:
    db.executemany('INSERT INTO books VALUES (?, ?, 1)', [(3, 'Emma'), (4, 'Persuasion')])
PY
  echo "Certificate for curl: $feed/routes.pem"
  ROUTES_FEED_KEY=$(openssl rand -hex 32)
  export ROUTES_FEED_KEY
  ./build/signed-feed --allow-https-listen=routes@127.0.0.1:18083 \
    --allow-tls-chain="routes=$feed/routes.pem" --allow-tls-key="routes=$feed/routes.key" \
    --allow-sqlite-live-read="catalog=$feed/books.db" \
    --allow-http-sqlite-read=catalog@https://127.0.0.1:18083 \
    --allow-http-cursor-sign=ROUTES_FEED_KEY@https://127.0.0.1:18083/books.feed \
    --allow-http-cursor-verify=ROUTES_FEED_KEY@https://127.0.0.1:18083/books.feed
)
```

In another terminal, paste the certificate path at `read`. The first request returns *Pride & Prejudice* and *Emma*. For the second request, paste just the path between `<` and `>` in the `Link` header. It returns *Persuasion* and a link back. Stop the listener with Ctrl-C.

```sh
read -r cert
base=https://127.0.0.1:18083
curl -i --cacert "$cert" "$base/featured"
read -r next
curl -i --cacert "$cert" "$base$next"
```

## Feature one book over loopback HTTPS

The [editor](bin/feature-server.kin) features one book, records its title in `feature_history` and checks the pending change before committing. Only `POST /featured` (`books.feature`) gets the writer through `dispatchWrite`. All three HTTP database grants must name that exact route. They authorize a write attempt, a transaction and a read on the writer’s connection. `Effect::HttpSqliteTransactionRead` requires its own grant even if the app already has CLI or independent HTTP read access.

Use `catalog` for the writer and all four database grants. Kin checks both `Query::table` writes and the verification read against `database/migrations/catalog`. The history insert supplies only `title`, so SQLite assigns the ID and uses the catalog’s `featured` default for `event_type`.

The conditional `UPDATE` must match exactly one unfeatured book. Zero or two matches return 409 and leave the shelf unchanged. After the history `INSERT`, `$tx->one<BookState>` looks up the title and checks that `featured` is `1`. If another book with that title was already featured, the read finds two rows. The editor returns 500 and rolls back both the update and the history entry.

The two writes share `maxChanges: 2`, including cascades. Exceeding that limit returns 500. A busy database returns 503. Check stored state before retrying a 500 because a commit outcome can be unknown.

**Use disposable data only.** The exact `Origin` header is required, but any local client can supply it. This demo has no authentication. Use the [Blood package setup and TLS precautions below](#try-the-same-routes-over-loopback-https). On Linux, start a fresh editor with its own WAL database and one-day identity:

```sh
kin permissions bin/feature-server.kin
kin build bin/feature-server.kin
(
  set -eu
  editor=$(mktemp -d /dev/shm/routes-write.XXXXXXXX)
  trap 'rm -f "$editor/books.db" "$editor/books.db-wal" "$editor/books.db-shm" "$editor/routes.key" "$editor/routes.pem"; rmdir "$editor"' EXIT
  openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 \
    -nodes -x509 -days 1 -subj /CN=routes -addext 'subjectAltName=IP:127.0.0.1' \
    -addext 'basicConstraints=critical,CA:FALSE' -addext 'extendedKeyUsage=serverAuth' \
    -keyout "$editor/routes.key" -out "$editor/routes.pem"
  chmod 600 "$editor/routes.key"
  python3 examples/new-catalog.py "$editor"
  echo "Certificate for curl: $editor/routes.pem"
  ./build/feature-server --allow-https-listen=routes@127.0.0.1:18082 \
    --allow-tls-chain="routes=$editor/routes.pem" --allow-tls-key="routes=$editor/routes.key" \
    --allow-sqlite-write="catalog=$editor/books.db" \
    '--allow-http-sqlite-write=catalog@https://127.0.0.1:18082#POST:books.feature' \
    '--allow-http-sqlite-write-scope=catalog@https://127.0.0.1:18082#POST:books.feature' \
    '--allow-http-sqlite-transaction-read=catalog@https://127.0.0.1:18082#POST:books.feature'
)
```

In a second terminal, paste the certificate path when prompted. The first request returns 204 after both changes commit. Repeat the curl command to get 409. The history query should still show just `[(1, 'The Secret Garden', 'featured')]`. Stop the editor with Ctrl-C to remove the temporary files.

```sh
read -r cert
base=https://127.0.0.1:18082
curl -i --cacert "$cert" -H "Origin: $base" -H 'Content-Type: application/json' \
  --data '{"title":"The Secret Garden"}' "$base/featured"
python3 -c 'import sqlite3, sys; print(sqlite3.connect(sys.argv[1]).execute("SELECT id, title, event_type FROM feature_history ORDER BY id").fetchall())' "${cert%/*}/books.db"
```

## Try the same routes over loopback HTTPS

The [session server](bin/server.kin) validates the route table and reads a standalone SQLite snapshot before opening the socket. The example uses Python 3’s `sqlite3` module to create a disposable catalog next to the test certificate. Kin checks the query against the migrations at build time, so the snapshot must supply the matching `books` columns at runtime. It needs no migration ledger.

With Blood 0.0.30, run these commands once from the **Kin compiler checkout root**, where `package.blood` and `package.lock` live. Run each command separately. `blood pkg fetch` caches the pinned crypto packages and native AWS-LC archive. The dry runs cache SQLite, HTTP and HTTPS dependencies for Kin’s frozen builds.

```sh
blood pkg fetch
blood pkg add bsqlite --caps Clock,Fs,Random,Stdio --dry-run
blood pkg add http --dry-run
blood pkg add tls.awslc --dry-run
```

Expect exit 0 from `fetch` and the `bsqlite` dry run. The `http` and `tls.awslc` dry runs each exit 3 with `authority approval required` **after caching the sources**. Leave the compiler manifest unchanged. Return to the **Routes checkout root** for the `kin` commands below.

`Sqlite::all<CatalogBook>` selects up to 100 featured titles in shelf order. The listener shares those titles as immutable `state:`. Restart to load a new snapshot. A missing `catalog` grant exits 2; a query error, invalid title type or more than 100 featured rows exits 1. Requests never query the database or save progress to it. The [offline handler](src/Http/Books.kin) uses built-in titles and needs no database.

With `maxConnections: 4` and `maxHandlers: 2`, the listener can serve two readers in parallel. Requests for the same live session run one at a time, including reads. One more request for that session can wait up to a second. If the queue is full or the wait expires, Kin returns 503 and closes the connection without running that request.

**Development only.** Blood 0.0.30's TLS integration is unaudited. Use a disposable identity, never a production key. The following Linux example uses OpenSSL only to create a one-day certificate for `127.0.0.1`. Keep the files outside the checkout, with no symlinks in their paths. The private key must be an owner-only, unencrypted PKCS#8 PEM file.

```sh
kin permissions bin/server.kin
kin build bin/server.kin
tls=$(mktemp -d /dev/shm/routes.XXXXXXXX)
openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 \
  -nodes -x509 -days 1 -subj /CN=routes -addext 'subjectAltName=IP:127.0.0.1' \
  -addext 'basicConstraints=critical,CA:FALSE' -addext 'extendedKeyUsage=serverAuth' \
  -keyout "$tls/routes.key" -out "$tls/routes.pem"
chmod 600 "$tls/routes.key"
python3 - "$tls/books.db" <<'PY'
import sqlite3, sys
db = sqlite3.connect(sys.argv[1])
db.executescript('''
    CREATE TABLE books (position INTEGER PRIMARY KEY, title TEXT NOT NULL, featured INTEGER NOT NULL);
    INSERT INTO books VALUES
        (2, 'The Left Hand of Darkness', 1),
        (1, 'Pride & Prejudice', 1),
        (3, 'The Wind in the Willows', 1),
        (4, 'The Secret Garden', 0);
''')
db.close()
PY
echo "Certificate for curl: $tls/routes.pem"
./build/server --allow-https-listen=routes@127.0.0.1:18080 \
  --allow-sqlite-read="catalog=$tls/books.db" \
  --allow-tls-chain="routes=$tls/routes.pem" --allow-tls-key="routes=$tls/routes.key" \
  --allow-session=routes-progress@127.0.0.1:18080 \
  --allow-cookie-read=routes_list@127.0.0.1:18080 \
  --allow-cookie-write=routes_list@127.0.0.1:18080
rm -f "$tls/routes.key" "$tls/routes.pem" "$tls/books.db"
rmdir "$tls"
```

In a private browser profile that trusts the disposable identity, open `https://127.0.0.1:18080/shelf/progress/edit`. Choose **Mark a book finished** to increment the count or **Reset count** to clear it. The [POST forms](resources/views/books/progress.kin.html) share the JSON API's session. Kin fills each `{{ csrf }}` slot using `csrf: $session->csrf()` and removes the verified `_token` before the handler reads `action`. A successful POST redirects with 303 to a fresh page, so refreshing does not repeat the write.

To log several books, enter `007` and choose **Add finished books**. The editor shows the original text and an error without changing the count. Replace it with `7` and submit again. The count increases by seven, the field clears and a confirmation replaces the error. Refresh after either submission to see that the feedback appears only once.

After Kin removes `_token`, `$fields->validate<ProgressBatch | ProgressFinish | ProgressReset>(by: 'action')` selects one strict input record. [Batch](src/Http/ProgressBatch.kin) requires a quantity from 1 to 50. [Finish](src/Http/ProgressFinish.kin) and [reset](src/Http/ProgressReset.kin) accept only `action`, so even a blank `quantity=` returns 400. Missing, duplicate or unknown actions and extra fields also return 400 without changing the count or replacing pending feedback.

For quantity errors, `FormFeedback::fromFields` takes only the decoded POST body and `remember: ['quantity']`. The editor escapes the old text and validates it again on submission. Missing, repeated or over-512-byte quantities leave the field blank. The error and success notices share one flash slot, so a later submission replaces pending feedback across tabs.

After marking a book finished, look for **Book marked as finished.** Refresh the page: the message disappears and the count stays. The form saves a `#[Flash]` notice in [ReadingProgress](src/Http/ReadingProgress.kin). Only the editor’s successful GET returns `SessionReply::ConsumeFlash`. HEAD, CSRF token fetches and JSON reads leave the notice pending. The API and the page’s JSON example use [FinishedCount](src/Http/FinishedCount.kin) so they never expose the notice. Rotating the session drops pending feedback and keeps the count. Reset ends the session.

Below the forms, a `pre` and `code` block shows the current JSON response for `GET /shelf/progress`. The captioned table lists the four API methods and their effects. Change the count and choose **View live JSON** to compare the example with the API response. The link uses `LocalUrl::parse('/shelf/progress')` to stay on the same origin and share the browser session.

Every POST, PUT, PATCH and DELETE on this listener requires exactly one `Origin: https://127.0.0.1:18080` and a CSRF token, even before a session exists. The browser submits the hidden field automatically. For API clients, send `X-CSRF-Token: Fetch` on a GET, keep the nonce cookie and send the returned token with the write. Fetch again after the first save, rotation, logout, expiry or restart. Invalid proofs return 403 before routing. Don't automatically retry writes. These checks do not authenticate clients.

The examples below fetch before every write. JSON and bodyless writes use the `X-CSRF-Token` header. For a URL-encoded POST such as `/preview/books`, send exactly one `_token` body field instead of the header. Kin removes it before dispatch. Never put tokens in a URL. The offline examples need no token.

The two preference grants cover only `routes_list`. PUT sets a one-day preference for bullets on `/shelf` and `/shelf/new`. DELETE restores numbering. Both edits include `Secure`, `HttpOnly` and `SameSite=Lax`. GET and HEAD never change the preference. Browsers share cookies across ports on the same host, so isolate untrusted HTTPS apps in separate browser profiles.

In another terminal, use curl 7.84 or newer and enter the printed certificate path at the prompt. This trusts the certificate for these requests only and keeps IP verification enabled. Use the same private cookie jar throughout:

```sh
printf 'Certificate path: '
read -r cert
base=https://127.0.0.1:18080
jar=$(mktemp)
routes() {
  curl -sS --noproxy '*' --cacert "$cert" --http1.1 -b "$jar" -c "$jar" -H "Origin: $base" "$@"
}
write_route() (
  token=$(routes -f -H 'X-CSRF-Token: Fetch' -o /dev/null \
    -w '%header{x-csrf-token}' "$base/shelf/progress") || exit 1
  test -n "$token" || exit 1
  printf 'X-CSRF-Token: %s\n' "$token" | routes -H @- -w '\nHTTP %{http_code}\n' "$@"
)
write_route -X PUT "$base/shelf/bullets"
routes "$base/shelf"  # <ul>
write_route -X DELETE "$base/shelf/bullets"
routes "$base/shelf"  # <ol>
```

In that same terminal, count finished books with a [typed session](bin/server.kin). `dispatchSessionWith<ReadingProgress, List<String>>` runs the [progress routes](src/Http/Books.kin) through the same router and middleware as the shelf. Each session keeps its own count in memory, separate from the shared catalog. The `__Host-kin-routes-progress` cookie holds an opaque ID. Progress expires after 30 minutes idle, 12 hours total or a server restart. Send no body to the progress endpoint.

```sh
progress=$base/shelf/progress
routes "$progress"; echo           # {"finished":0}, no session created
write_route -X POST "$progress"    # {"finished":1}
write_route -X POST "$progress"    # {"finished":2}
write_route -X PUT "$progress"     # 204, replace the ID and revoke the old one
routes "$progress"; echo           # {"finished":2}
write_route -X DELETE "$progress"  # 204, revoke the ID and expire the cookie
routes "$progress"; echo           # {"finished":0}
```

Other routes leave the count alone. Inspect the response headers and captured book ID:

```sh
routes -i "$base/books/?page=2"  # 200, X-Handler: books.index
routes -i "$base/books/007"      # 200, body: 007
write_route -H 'Content-Type: application/json' -d '{"title":"A Book"}' "$base/preview/books?tag=a+b&tag=tea"
write_route -X PATCH "$base/books/007"     # 403 from middleware
write_route -X PATCH "$base/books/latest"  # 405 from the router
routes -i "$base/missing"          # 404
rm "$jar"
```

Press Ctrl-C in the first terminal to stop, then run the cleanup lines there. On Ctrl-C or SIGTERM, the listener stops accepting connections and closes idle connections, unfinished handshakes and incomplete uploads. With `drainTimeoutMs: 5000`, active handlers, replies and TLS shutdown share five seconds. If time runs out, Kin closes the remaining sockets and waits for workers before the demo exits with status 1.

The listener allows three seconds for a TLS 1.3 handshake. Each connection can serve up to 50 successive HTTP/1.1 requests and closes after 1.5 seconds idle. Kin checks cookies and sessions afresh on every request.

The listener requires the exact `Host: 127.0.0.1:18080`, caps request bodies at 4,096 bytes and gives reads and writes five seconds each. Other local processes can connect. The HTTPS grants give no outbound or general file access.

## Keep reading progress across HTTPS restarts

The [persistent server](bin/persistent-server.kin) is an opt-in alternative to `bin/server.kin` on the same port. Both use the [reading progress forms and API](src/Http/ReadingProgress.kin). The persistent example uses sample titles and its own `routes-persistent` session cookie. It needs neither SQLite nor the list preference grants. The default server still keeps progress in memory.

Use a **dedicated standalone Valkey primary** with verified TLS and `maxmemory-policy noeviction`. Never share it with the public shelf cache, even through a DNS alias. The default Valkey user must be able to run `CONFIG GET maxmemory-policy`, `ROLE` and `EVAL`. This transport is experimental. An unavailable or evicting store returns 503 with no local fallback. Don't retry a write automatically: it may have committed.

Follow the [Redis package setup](#opt-in-to-shared-caching-with-valkey). Replace `sessions.example.invalid` in the source and grant with the store's DNS name. Supply `ROUTES_SESSION_PASSWORD` and a separate `ROUTES_SESSION_CSRF_KEY` through the host secret manager. The latter must encode 32 random bytes in standard Base64. Only their names appear below.

Stop the default server. Use the [disposable certificate setup](#try-the-same-routes-over-loopback-https) through `chmod 600` and keep `$tls` for both runs. From the Routes root:

```sh
kin permissions bin/persistent-server.kin
kin build bin/persistent-server.kin
./build/persistent-server --allow-https-listen=routes@127.0.0.1:18080 \
  --allow-tls-chain="routes=$tls/routes.pem" --allow-tls-key="routes=$tls/routes.key" \
  --allow-session=routes-persistent@127.0.0.1:18080 \
  --allow-session-valkey=routes-persistent:routes_demo:v4:ROUTES_SESSION_PASSWORD:ROUTES_SESSION_CSRF_KEY@https://127.0.0.1:18080=rediss://sessions.example.invalid:6379
```

Open `https://127.0.0.1:18080/shelf/progress/edit` in a private profile that trusts the disposable certificate. Mark a book finished. Stop only the app, rerun the listener with the same settings and refresh the page in the same profile. The count should survive. Reset it, restart and check that it stays at zero. Stop the app and remove the disposable identity when finished.

Version 4 accounts for the new `groups` field in `FormFeedback`. Older readers reject it even when the group map is empty. Drain older replicas before switching. Earlier sessions start over. Keep the same origin, session name, namespace, version and CSRF key across compatible replicas. Never reuse a retired namespace or version after a restore: it could revive logged-out sessions.

## Inspect an optional HTTPS client

The [client example](bin/client.kin) uses a fixed `GET https://books.example/health` request with no credentials. Building it requires libcurl with HTTPS and asynchronous DNS. These commands inspect the grant and route the request locally without making a network call:

```sh
kin permissions bin/client.kin
kin build bin/client.kin
./build/client --allow-http=GET@https://books.example --
# Local HTTP 200: health
```

Kin checks the grant before the script starts, even for the local preview. The grant covers GET on every path and query at that exact origin. Missing, extra, duplicate or mismatched grants exit 2. The default `routes` demo needs no network grant.

Appending `send` after `--` calls `Client::send` and can generate DNS and HTTPS traffic. The `.example` host is reserved, so expect a failure rather than a live service. The call has a two-second timeout and a 4,096-byte response limit. It prints only the HTTP status on success and exits 1 on transport failure.

### Check a bearer grant offline

The separate [bearer example](bin/bearer.kin) calls `Client::sendBearer` for `GET https://books.example/books`. Run it with an empty environment so Kin stops before DNS. Both examples below exit 1. Never use a real credential: a valid token would let the client attempt a network request.

```sh
kin permissions bin/bearer.kin
kin build bin/bearer.kin
grant=--allow-http-bearer=ROUTES_DEMO_TOKEN:GET@https://books.example
env -i ./build/bearer "$grant"
# Missing demo credential
env -i ROUTES_DEMO_TOKEN='invalid example' ./build/bearer "$grant"
# Invalid demo credential
```

The grant binds the environment name, method and exact origin, including any nondefault port. Kin allows only one origin per credential name in a script. Separate HTTP and secret grants cannot substitute for this grant. The command prints only a status or a fixed error message and never retries anonymously.

## Preview an overnight maintenance window

The [maintenance example](bin/maintenance.kin) pauses `books.create` for 45 minutes starting at 23:30 UTC on February 29, 2024. It adds a `Duration` to the starting `Instant` to find the end, without reading a clock.

Supply a UTC date and time as two arguments or a single timestamp with `Z` or a numeric offset. The first two previews below show the same instant. The third shows the end of the window.

```sh
kin build bin/maintenance.kin
./build/maintenance -- 2024-02-29 23:30:00
./build/maintenance -- 2024-03-01T00:30:00+01:00
./build/maintenance -- 2024-03-01 00:15:00
```

At the start, `POST /books` reports `503 Service Unavailable`. At the end it returns to `books.create`. `GET /books`, the 405 for `DELETE /books` and the 404 for `/missing` stay the same. Times accept up to six fractional digits. Invalid dates and times exit 2 with no route output.

## Pipe your own requests

The [batch command](bin/batch.kin) reads one UTF-8 JSON array from stdin, up to 1 MiB including whitespace. With Kin and the Blood SDK on your path, run:

```sh
kin permissions bin/batch.kin
kin build bin/batch.kin
printf '%s\n' '[{"path":"/books","method":"POST"},{"path":"/missing"},{"path":"/","method":"DELETE"}]' | ./build/batch --allow-stdin
```

This writes `[200,404,405]` to stdout in input order and exits 0. A missing route or disallowed method is a valid routing result. The `#[Pure]` routing helper validates the whole batch first.

To hide whether a path exists when the method is disallowed, put `--hide-methods` after the `--` separator. The same batch now returns `[200,404,404]`:

```sh
printf '%s\n' '[{"path":"/books","method":"POST"},{"path":"/missing"},{"path":"/","method":"DELETE"}]' | ./build/batch --allow-stdin -- --hide-methods
```

For shell pipelines, `--format=lines` writes one status per request. This prints `200` and `404` on separate lines. An empty array produces no lines.

```sh
printf '%s\n' '[{"path":"/"},{"path":"/books","method":"DELETE"}]' | ./build/batch --allow-stdin -- --format=lines --hide-methods
```

`Options::parse` reads the words that `Args::all()` receives after `--`. The flag and format can appear in either order. `--format=json` is the default. Use `=` for the format value. Unknown or repeated options, positional arguments, invalid formats and a missing `--allow-stdin` grant exit 2 before reading input. Option indexes start at zero after the separator.

`#[Effects]` declares argument access, stdin, stdout and stderr. If reading or processing the batch fails, the command writes diagnostics to stderr, leaves stdout empty and exits 1. `Json::validateEach<Request>` checks each request independently and returns the list only if every row passes. The first number in each JSON Pointer is the zero-based request index:

```sh
printf '%s\n' '[{"path":"/"},{"method":"PATCH"},{"path":false}]' | ./build/batch --allow-stdin
# Unknown method at /1/method
# Missing field at /1/path
# Wrong type at /2/path
```

Kin reports missing fields when each object closes. A syntax error, duplicate key or unknown field replaces earlier diagnostics. More than 16 issues produces only `JSON resource limit exceeded`.

The built-in demo still runs with `kin build bin/routes.kin` followed by `./build/routes`, without a flag or a pipe.

## Share a batch validation report

Use [batch-issues](bin/batch-issues.kin) when someone needs to fix a request without seeing the submitted values or arbitrary key names. It validates the same 1 MiB input as `batch` without routing it. It writes a JSON array to stdout and exits 1 for invalid input. A valid batch, even one containing unknown routes, prints `[]` and exits 0.

```sh
kin build bin/batch-issues.kin
printf '%s\n' '[{"method":"PATCH"},false]' | ./build/batch-issues --allow-stdin
# [{"code":"unknown_enum","path":"/0/method"},{"code":"missing_field","path":"/0/path"},{"code":"wrong_type","path":"/1"}]
printf '%s\n' '[{"path":"/","extra":true}]' | ./build/batch-issues --allow-stdin
# [{"code":"unknown_field","path":null}]
```

`JsonIssue::fromJson` hides paths by default. With `rows: true`, the command allows only the row itself (`''`), `/path` and `/method`, keeping the original row index. Unknown and duplicate keys always have a null path. Use `batch` locally for detailed diagnostics including key names and syntax offsets.

For a [snapshot](src/Routing/RouteSnapshot.kin), pass `--snapshot` after the argument separator. `JsonIssue::fromJsonRows` uses `at: '/paths', paths: ['']` to show only the index of an invalid path. Errors about the list itself, the method or the context keep their codes but have a null path.

```sh
printf '%s\n' '{"paths":["/",false],"method":"PATCH"}' | ./build/batch-issues --allow-stdin -- --snapshot
# [{"code":"wrong_type","path":"/paths/1"},{"code":"unknown_enum","path":null}]
```

Use `--counts` to check a list of [match counts](src/Routing/MatchCounts.kin). Each row needs integer `hits` and `total`, with `0 ≤ hits ≤ total`. `Json::validateRows<CountBatch>` checks each row independently, so one report can include both an impossible count and a missing field:

```sh
printf '%s\n' '{"counts":[{"hits":3,"total":2},{"hits":false},{"hits":0,"total":0}]}' | ./build/batch-issues --allow-stdin -- --counts
# [{"code":"validation","path":"/counts/0"},{"code":"wrong_type","path":"/counts/1/hits"},{"code":"missing_field","path":"/counts/1/total"}]
```

The comparison involves both fields, so a failed comparison points to the row. Only the row, `/hits` and `/total` are allowed under `/counts`. The report omits submitted values and internal validator names.

Use `--shelf` to check a named reading list with one to eight titles of up to 160 code points each. `#[NotBlankAscii]` rejects an empty name or title and strings containing only ASCII whitespace. It leaves surrounding spaces intact and treats a nonbreaking space as content. Duplicate titles are allowed.

```sh
printf '%s\n' '{"name":" ","titles":["Emma","\t",false]}' | ./build/batch-issues --allow-stdin -- --shelf
# [{"code":"validation","path":"/name"},{"code":"validation","path":"/titles/1"},{"code":"wrong_type","path":"/titles/2"}]
```

Only `/name`, `/titles` and individual title indexes can appear in the report. The command checks the draft without saving it or generating a link.

## Trim a shelf before checking lengths

The offline [normalize-shelf command](bin/normalize-shelf.kin) reads up to 1 MiB of JSON. Unlike `batch-issues --shelf`, it prints the cleaned name and titles on success. `#[TrimAscii]` removes ASCII whitespace from both ends of the name and each title before Kin checks for blank text and applies the 160-code-point limit. Internal spaces, nonbreaking spaces, order and duplicates stay intact.

```sh
kin build bin/normalize-shelf.kin
printf '%s\n' '{"name":"  Weekend ","titles":["  Emma\t","  C++  & Tea "]}' | ./build/normalize-shelf --allow-stdin
# {"name":"Weekend","titles":["Emma","C++  & Tea"]}
printf '%s\n' '{"name":"Weekend","titles":["Emma"," \t ",false]}' | ./build/normalize-shelf --allow-stdin
# stderr: [{"code":"validation","path":"/titles/1"},{"code":"wrong_type","path":"/titles/2"}]
```

Supply one to eight titles. A padded 160-code-point title passes if trimming brings it back to 160. Invalid drafts exit 1 with no stdout. The error report uses the same redacted paths as `batch-issues --shelf`.

## Match a batch with optional context

The [snapshot command](bin/snapshot.kin) matches paths offline in input order, including duplicates. `method` applies to the whole batch. Its `Option<HttpMethod>` accepts `GET`, `POST` or `DELETE`. Omitting it selects GET; explicit `null` is invalid.

`context` uses `Option<?JsonSubtree>`. Omit it to receive only `statuses`, send `null` to get `null` back, or send an object or array to preserve its internal whitespace, key order, number spelling and escapes.

`#[DefaultValue(Option::none())]` lets `new SnapshotResult($codes)` leave `context` out of the response. The command passes the input option through so that an explicit `null` stays distinct from an omitted key.

```sh
kin build bin/snapshot.kin
printf '%s\n' '{"paths":["/books","/health","/missing"],"method":"POST"}' | ./build/snapshot --allow-stdin
# {"statuses":[200,405,404]}
printf '%s\n' '{"paths":["/health"],"context":null}' | ./build/snapshot --allow-stdin
# {"statuses":[200],"context":null}
printf '%s\n' '{"paths":["/books","/missing","/books"],"context":{ "z": 1.20e+03, "a": "\u0061" }}' | ./build/snapshot --allow-stdin
# {"statuses":[200,404,200],"context":{ "z": 1.20e+03, "a": "\u0061" }}
```

The entire UTF-8 input must fit in 1 MiB, including whitespace. Supply 1 to 4,096 paths of at most 8,192 Unicode code points each. Kin checks JSON syntax and duplicate keys inside `context` even though the router never reads its contents. Invalid input exits 1 with no stdout. For example, an empty list reports `Json::Count at /paths` on stderr.

`Json::validate<RouteSnapshot>` reports invalid list elements alongside errors in the rest of the snapshot:

```sh
printf '%s\n' '{"paths":[false,"/",1],"method":"PATCH"}' | ./build/snapshot --allow-stdin
# Wrong type at /paths/0
# Wrong type at /paths/2
# Unknown method at /method
```

## Label a batch for tracing

The [trace command](bin/trace.kin) keeps the same stdout and options as `batch`. It writes one public label to stderr for a valid batch. Only `trace` requires `--allow-random`.

```sh
kin build bin/trace.kin
./build/trace --allow-stdin --allow-random < examples/requests.json
```

The label contains a batch UUID (`toString()`), an eight-byte span ID (`toHex()`) and a sampling bucket from 0 through 99. For example, a log collector could keep buckets 0 through 9 for a 10% sample. These labels are public identifiers, never credentials. Invalid input produces only the error, without a label.

## Convert a span ID for a URL

Pass just the `span=` value from a trace to [span](bin/span.kin). The command needs no random grant. These examples convert `001122334455feff` to `AQARIjNEVf7_` and back:

```sh
kin build bin/span.kin
./build/span -- encode 001122334455feff
./build/span -- decode AQARIjNEVf7_
```

The 12-character label encodes a version byte (`01`) followed by the eight span bytes in unpadded Base64URL. Decoding checks the length and version before slicing off the prefix and returning lowercase hex. Invalid data exits 1 with empty stdout. The label is reversible and provides no authentication.

For raw span IDs, [span-pipe](bin/span-pipe.kin) uses the same codec without hex conversion or a trailing newline. `encode` reads exactly eight bytes and writes a 12-byte label. `decode` reverses the operation. This pipeline prints `00 11 22 33 44 55 fe ff`:

```sh
kin build bin/span-pipe.kin
printf '%s' 'AQARIjNEVf7_' | ./build/span-pipe --allow-stdin-bytes --allow-stdout-bytes -- decode | od -An -tx1
```

Pipe or redirect stdout in both modes. Kin refuses binary output to a terminal and requires both binary grants, even when encoding a printable label. Use `printf` without a newline: short, oversized or malformed input exits 1 without writing a prefix.

## Measure batch processing time

The [timed command](bin/timed.kin) keeps the same stdout and options as `batch`. On success it writes the UTC start time and elapsed microseconds to stderr. Only this command needs clock grants.

```sh
kin permissions bin/timed.kin
kin build bin/timed.kin
./build/timed --allow-stdin --allow-wall-clock --allow-monotonic-clock < examples/requests.json
```

`Clock::now()` supplies the timestamp. Two monotonic `Clock::tick()` readings measure decoding, routing and formatting with `elapsedSince()`. The interval excludes waiting for stdin and writing the result. A failed batch prints only its error, without a timing line.

## Configure the default output format

Use [configured](bin/configured.kin) to set a default for stdin batches with `ROUTES_FORMAT`. The regular `batch` command ignores the environment and still needs only `--allow-stdin`.

```sh
kin permissions bin/configured.kin
kin build bin/configured.kin
ROUTES_FORMAT=lines ./build/configured --allow-stdin --allow-env=ROUTES_FORMAT < examples/requests.json
```

This prints `200`, `404` and `405` on separate lines. Add `-- --format=json` to override the default for one run. `--hide-methods` works in either format.

Grant `ROUTES_FORMAT` even when it is unset. An unset variable selects `json`. A present value must be exactly `json` or `lines` (at most five UTF-8 bytes). Empty or invalid values exit 1 before reading stdin, even with a command-line override. A missing grant exits 2. Neither diagnostic prints the value.

## Check credential readiness

The standalone [ready command](bin/ready.kin) checks only whether Kin can read an opaque `ROUTES_TOKEN` of 1 to 4,096 bytes. It does **not** authenticate, contact a service or grant access to routes. No other command requires this credential.

Try it with an isolated synthetic value:

```sh
kin permissions bin/ready.kin
kin build bin/ready.kin
env -i ROUTES_TOKEN=synthetic ./build/ready --allow-secret=ROUTES_TOKEN
```

Success is silent (exit 0). Missing, empty and oversized values all produce `Routes credential unavailable` on stderr (exit 1). Missing or incorrect grants exit 2. The grant takes only the name, never the value. `--allow-env` cannot substitute for `--allow-secret`.

## Try an operator password check

This local example uses a synthetic password and a disposable Argon2id record. [enroll](bin/enroll.kin) creates the record once. [operator](bin/operator.kin) verifies it before printing the route listing. This check applies only to `operator`. The other demos still show their routes without a password.

```sh
kin build bin/enroll.kin
kin build bin/operator.kin
(
  set -e
  dir=$(mktemp -d)
  trap 'rm -f "$dir/operator.phc"; rmdir "$dir"' EXIT
  printf '%s' 'synthetic-demo' | ./build/enroll --allow-stdin-password --allow-password-hash --allow-create=operator="$dir/operator.phc"
  printf '%s' 'synthetic-demo' | ./build/operator --allow-stdin-password --allow-password-verify --allow-read=operator="$dir/operator.phc"
)
```

Kin reads the exact password bytes, including any final newline. A mismatch exits 1 with no listing. A matching older supported profile prints a rehash reminder on stderr. The verifier cannot generate hashes or rewrite the record. Keep real passwords and stored hashes private.

## Replay a saved batch

The [replay command](bin/replay.kin) reads a regular file instead of stdin. The input name is `requests`. You choose the file at launch, before any application options:

```sh
kin permissions bin/replay.kin
kin build bin/replay.kin
./build/replay --allow-read=requests=examples/requests.json
./build/replay --allow-read=requests=examples/requests.json -- --format=lines --hide-methods
```

The [sample batch](examples/requests.json) returns `[200,404,405]` by default. The second command prints `200`, `404` and `404` on separate lines. Both commands use the same 1 MiB limit and JSON validation as stdin.

Grant a trusted path exactly once. Relative paths start in the launch directory. A missing or duplicate grant, an inaccessible file, a directory or a final symlink exits 2. Invalid content exits 1 with no partial results. `batch` still needs only `--allow-stdin`.

## Route an encrypted sample batch

[seal](bin/seal.kin) encrypts up to 1 MiB of input. [open-batch](bin/open-batch.kin) authenticates and decrypts it before parsing the JSON. It prints only the status array. Each command has permission for one direction.

This example keeps a fresh key and the encrypted batch in memory. It prints `[200,404,405]` for the synthetic sample.

```sh
kin build bin/seal.kin
kin build bin/open-batch.kin
python3 - <<'PY'
import base64, pathlib, secrets, subprocess

env = {'ROUTES_ARCHIVE_KEY': base64.b64encode(secrets.token_bytes(32)).decode('ascii')}
sample = pathlib.Path('examples/requests.json').read_bytes()
sealed = subprocess.run(['./build/seal', '--allow-stdin-bytes', '--allow-stdout-bytes',
                         '--allow-encrypt=ROUTES_ARCHIVE_KEY'],
                        input=sample, env=env, stdout=subprocess.PIPE, check=True)
subprocess.run(['./build/open-batch', '--allow-stdin-bytes', '--allow-decrypt=ROUTES_ARCHIVE_KEY'],
               input=sealed.stdout, env=env, check=True)
PY
```

Both commands fix the context to `routes:demo:requests:v1` in code. Neither trusts the input to choose its own context. A different context, wrong key, damaged envelope or invalid batch exits 1 without output. This example does not prevent replay.

## Verify a batch before routing

The [verify command](bin/verify.kin) checks a raw 32-byte HMAC-SHA-256 tag against the exact stdin bytes (up to 1 MiB) before decoding UTF-8 or parsing JSON. It can verify tags but cannot sign them. The other commands need no HMAC grants.

This example uses Python to create a disposable test key and tag for the sample batch. Only the key name appears in the launch grant. The command prints `[200,404,405]`.

```sh
kin build bin/verify.kin
python3 - <<'PY'
import hmac, pathlib, secrets, subprocess, tempfile

body = pathlib.Path('examples/requests.json').read_bytes()
key = secrets.token_hex(32)
with tempfile.TemporaryDirectory() as directory:
    tag = pathlib.Path(directory) / 'batch.tag'
    tag.write_bytes(hmac.digest(key.encode(), body, 'sha256'))
    subprocess.run(['./build/verify', '--allow-stdin-bytes',
                    f'--allow-read-bytes=tag={tag}', '--allow-hmac-verify=ROUTES_BATCH_KEY'],
                   input=body, env={'ROUTES_BATCH_KEY': key}, check=True)
PY
```

Changing even a trailing newline invalidates the tag. Rejected or malformed batches exit 1 with empty stdout. Missing or mismatched grants exit 2. Verification does not prevent replay of a previously accepted batch.

## Save a report and update the latest copy

The [export command](bin/export.kin) writes the same bytes as `replay` to two files instead of stdout. Use a fresh report name for each run and keep the same `latest` path. Choose distinct paths in trusted, existing directories.

```sh
kin permissions bin/export.kin
kin build bin/export.kin
./build/export --allow-read=requests=examples/requests.json \
  --allow-create=report=build/run-001.json \
  --allow-replace=latest=build/latest.json
```

Both files contain `[200,404,405]` followed by a newline. To save one status per line or mask method mismatches, append `-- --format=lines --hide-methods`. Each input and output has a 1 MiB limit. Success is silent.

Each file is atomic **separately**. If the report already exists, export exits 1 and leaves both files untouched. After creating the report, export creates or replaces `latest`. If that second write fails, the report remains and stderr explains which step failed. Missing or mismatched grants exit 2 before either write.

## How the demo works

The batch is a `List<String | Request>`. [Request::fromInput](src/Routing/Request.kin) returns an existing request unchanged when `$input is Request`. After that early return, Kin knows the input is a path string and the new request defaults to GET.

`Request::routePath` ignores query strings and fragments when matching, but the report keeps the original input. For example, `/search?q=café` finds `/search`, and `/authors/#résumés` first tries `/authors/` and then `/authors`. An exact path takes priority. The router leaves `/` and repeated slashes alone.

[Router](src/Routing/Router.kin) resolves each input once and pairs the request with its result in an immutable `(Request, RouteOutcome<String>)` tuple. `partition` splits those pairs into **Matches** (200) and **Misses** (404 or 405). Both groups keep the original order and duplicates, so the last item in **Misses** is the last failed request in the batch.

`groupBy` uses the original request order to show which methods people tried on repeated paths. It ignores queries and fragments. `/` appears first with `GET, POST`, then `/books` with `POST, DELETE, GET`. Unlike an `Allow` header, this list includes unsuccessful attempts and repeats. `every` and `any` reuse the `partition` predicate to report whether all, some or none of the attempts matched. Both sample paths show `some matched` because each includes one rejected method.

For reverse lookup, `$router->byHandler()` uses `keyBy` to index [route entries](src/Routing/Route.kin) by handler name. `books.index` identifies `GET /books`. If `GET /library` also uses `books.index`, the example reports `DuplicateKey(1, 3)` instead of choosing a route. These are zero-based positions in registration order, counting each method separately. Forward routing still works with shared handlers.

If you already have a `Request`, `$router->resolve($request)` returns just the [`RouteOutcome<String>`](src/Routing/RouteOutcome.kin). `Matched` carries the handler name. The return type tells Kin which `NotFound` to use even though that case has no fields.

Kin infers the output type of [`RoutePresenter<T>`](src/Routing/RoutePresenter.kin) from its [response policy](src/Routing/ResponsePolicy.kin).

[StatusCode](src/Routing/StatusCode.kin) returns an `Int` for counting hits. [ShowMethods](src/Routing/ShowMethods.kin) and [HideMethods](src/Routing/HideMethods.kin) return a `String` that lists allowed methods or masks a method mismatch as a 404.

The [metrics helper](src/Routing/helpers.kin) takes a validated [MatchCounts](src/Routing/MatchCounts.kin) record. `#[Validate]` rejects negative hits and counts above the batch total. Zero hits out of zero requests is a valid empty batch, so the report shows `N/A`.

The [counts example](bin/counts.kin) starts with 6 hits out of 9 requests. `$batch->with(total: 5)` fails because 6 hits no longer fit. `$batch->with(total: 5, hits: 5)` succeeds because Kin validates the final pair. Neither update changes the original.

`sortBy` orders a copy of the routes by path before [Page::split](src/Routing/Page.kin) divides the listing into pages of four rows. Equal paths keep their registration order, so `GET /books` still precedes `POST /books`. Sorting the listing leaves the reverse index unchanged.

Each batch reports its last unmatched request, or `none` if every request matched or the batch was empty. In `$lastMiss?->method->value`, only the request can be null. Every request has an HTTP method.

`$router->listing()` takes a `Map<String, ?String>` of labels keyed by handler name. A missing key keeps the name, a string replaces it, and `null` shows just the method and path. Labels never change which handler the router selects.

The separate [Request lines](src/Routing/RequestLines.kin) example reads a single string with both LF and CRLF line endings. `RequestLines::create()` compiles all four patterns before calling the private constructor. The resulting reader can reuse them across reports.

`Regex->split` keeps empty fields. The report skips empty lines during indexed iteration because `filter` would renumber the results. With a blank line at line 3, `GET books` is the fifth nonempty request but the error points to line 6 in the input. These examples don’t affect the batch metrics.

`find` captures `method` and `path` from `METHOD /path`. `Request::fromMatch` checks the method against `HttpMethod`. `GET books` is malformed, `GET /missing` reaches the router and returns 404, and `DELETE /authors` returns 405.

After routing, `isMatch` checks whether `?` appears before any `#`. `Ok(true)` calls the private `maskQuery` helper, `Ok(false)` keeps the line unchanged, and `Err` propagates the regex failure. For example, `/search?q=café&tag=kin&tag=routes` prints as `/search?q=[hidden]&tag=[hidden]&tag=[hidden]`, while `/search#notes?q=café` stays intact.

The **JSON batches** example decodes the entire array as `List<Request>` before routing. Each object needs a string `path`. Omitting `method` selects `GET`; an explicit value must be `GET`, `POST` or `DELETE`. For example, `[{"path":"/"},{"path":"/missing"}]` returns `[200,404]` in request order.

A bad field rejects the whole batch. `[{"path":"/"},{"path":"/books","method":"PATCH"}]` reports `Unknown method at /1/method` without returning a status for the first request. The example also covers `null`, missing, extra and duplicate fields, and malformed JSON.

The regex example needs `g++`, `binutils` and `libre2-dev` on Debian. With Kin and the Blood SDK on your path, run from the project root:

```sh
kin build bin/routes.kin
./build/routes

kin build bin/counts.kin
./build/counts
```

Kin reads the local PSR-4 mapping in [composer.json](composer.json) directly. No Composer install is needed.
