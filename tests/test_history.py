import sys; sys.path.insert(0, ".")
from pokecheck.core.history import analyze_runner
from pokecheck.core.models import fmt_time

class Fake:
    def find_user(self, n): return {"id": "u1", "names": {"international": "Cheater"}, "signup": "2023-05-01T00:00:00Z"}
    def user_runs(self, uid, progress=None):
        g = {"data": {"id": "g1", "names": {"international": "Pokémon Red/Blue"}}}
        c = {"data": {"id": "c1", "name": "Any% Glitchless"}}
        mk = lambda i, d, t, st="verified": {"id": f"r{i}", "game": g, "category": c, "level": None, "date": d,
              "times": {"primary_t": t}, "status": {"status": st}, "videos": {"links": [{"uri": "https://youtu.be/x"}]},
              "values": {"v1": "classic"}, "weblink": "w"}
        return [mk(1, "2023-06-01", 7000), mk(2, "2023-07-15", 6700), mk(3, "2023-09-01", 6400, "rejected"),
                mk(4, "2023-12-26", 6232)]
    def category_variables(self, cid): return [{"id": "v1", "is-subcategory": True, "values": {"values": {"classic": {"label": "Classic"}}}}]
    def leaderboard(self, g, c, v, top=20):
        return {"runs": [{"place": 1, "run": {"times": {"primary_t": 6232}, "players": [{"rel": "user", "id": "u1"}]}},
                         {"place": 2, "run": {"times": {"primary_t": 6292}, "players": [{"rel": "user", "id": "u2"}]}}],
                "players": {"data": [{"id": "u1", "names": {"international": "Cheater"}}, {"id": "u2", "names": {"international": "pokeguy"}}]}}
r = analyze_runner("x", client=Fake())
for g in r.groups: print(g.label, g.rank, [fmt_time(p.time_s) for p in g.pbs])
for f in r.findings: print(f.severity, f.kind, f.detail)
