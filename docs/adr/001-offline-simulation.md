# One local event-driven simulator 
Accepted for the hackathon. Browser-only execution makes deployment simple but makes it harder to test an independent Python evaluator and isolate experiment state. A full async server with persistent storage would add setup and multiple clock owners. We use one Python clock and a same-origin HTTP UI; the client may animate the reported progress but never selects an edge. Mutations finish before replying. This costs a local round trip per step and intentionally supports a single demonstration session. Benchmark calculations never mutate that session.

