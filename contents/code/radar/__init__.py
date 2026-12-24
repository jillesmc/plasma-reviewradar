"""Review Radar backend package (Python 3 standard library only).

Modules:
  clock     -- frozen-clock aware time helpers (RADAR_NOW)
  settings  -- --settings JSON parsing, defaults, clamping, scopeHash
  classify  -- pure: GraphQL node -> persisted Node -> classified Item
  diff      -- pure: previous state + items -> next state, view, transitions
  state     -- per-instance StateStore (flock, atomic write)
  schedule  -- pure: tick planning, rate-limit modes, nextPollAt
  gh        -- the only module that runs gh (RADAR_GH)
  dnd       -- the only module that runs qdbus6, or qdbus on Plasma 5 (RADAR_DND)
  poller    -- two-phase poll, act verbs, snapshot assembly
"""

SCHEMA = 1
