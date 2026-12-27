# Routes

Start with [bin/routes.kin](bin/routes.kin). It registers five paths, runs example requests in memory and prints a paginated route listing. No web server is involved.

[Router](src/Routing/Router.kin) returns a [RouteOutcome](src/Routing/RouteOutcome.kin). The [presenter](src/Routing/RoutePresenter.kin) uses a response policy to show allowed methods or mask a method mismatch as a 404.

The [helpers](src/Routing/helpers.kin) calculate the match rate and split the route listing into [pages](src/Routing/Page.kin). `paginate<T: Immutable>` works with strings or immutable records such as `Request`.

With Kin and the Blood SDK on your path, run from the project root:

```sh
kin build bin/routes.kin
./build/routes
```

Kin reads the local PSR-4 mapping in [composer.json](composer.json) directly. No Composer install is needed.
