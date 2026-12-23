"""Serve only a synthetic trial page on loopback, without access logs."""

from http.server import BaseHTTPRequestHandler, HTTPServer

PAGE = b"""<!doctype html><html lang=en><meta charset=utf-8>
<title>Garden club practice</title>
<style>body{font:20px system-ui;max-width:44em;margin:5em auto}
textarea,button{font:inherit;padding:.5em;margin:.5em 0}textarea{width:90%}</style>
<h1>Garden club practice</h1>
<main><textarea aria-label="Notes" rows=5 autofocus></textarea></main>
<aside aria-label="News"><h2>News</h2><p>Seed exchange on Saturday at noon.</p>
<output role=status id=tick></output></aside>
<details><summary>Resources</summary>
<p>Spring bulbs and summer herbs</p>
<button aria-expanded=false aria-controls=seeds>Seed catalogue</button>
<p hidden id=seeds>Peas, beans and carrots</p></details>
<section aria-label="East"><button>Schedule</button><span role=status>Open</span></section>
<section aria-label="West"><button>Schedule</button><span role=status>Ready</span></section>
<script>
let n=0;setInterval(()=>tick.textContent='Update '+(++n),1000);
document.querySelector('[aria-controls]').onclick=function(){
 seeds.hidden=!seeds.hidden;this.setAttribute('aria-expanded',!seeds.hidden)
};
for(const b of document.querySelectorAll('section button')){
 b.setAttribute('aria-pressed','false');
 b.onclick=()=>{b.setAttribute('aria-pressed','true');b.nextElementSibling.textContent='Chosen'};
}
</script></html>"""


class Trial(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path != "/":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)


if __name__ == "__main__":
    with HTTPServer(("127.0.0.1", 18763), Trial) as server:
        server.serve_forever()
