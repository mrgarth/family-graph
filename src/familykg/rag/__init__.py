"""GraphRAG question answering over the materialized family graph.

    question -> entity resolution -> text-to-SPARQL (grounded in the TBox)
             -> guardrails -> run -> answer, with retries and a subgraph fallback

Every stage is recorded in a trace the UI shows and the question log keeps.
"""
