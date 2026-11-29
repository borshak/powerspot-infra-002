// CloudFront Function (runtime cloudfront-js-2.0), event: viewer request (infra ADR-0008 D3).
// Client routes (/settings, /practice/…) have no dot and get the app shell — the same rule as the
// `@route` rewrite in ../caddy/Caddyfile. Files always have an extension, so a missing asset stays
// an honest error instead of index.html.
function handler(event) {
  var request = event.request
  if (/^[^.]*$/.test(request.uri)) request.uri = '/index.html'
  return request
}
