# **Evolve-on-Graph (EoG) Architecture & Implementation Design for Dual-Graph Harness**

Engineering Specification for Autonomous Multi-Hop Graph Reasoning, Topology Synthesis, and Self-Play Reinforcement Learning on Local Silicon

# **1\. Executive Summary & Architectural Objective**

This specification details the end-to-end architecture and implementation roadmap for an annotation-free, self-evolving Knowledge Graph (KG) multi-hop reasoning system. Based on the **Evolve on Graph (EoG)** paradigm (arXiv:2610.35598), this engine is designed to operate within the **Graph Harness** dual-graph ecosystem, executing deterministic graph verification alongside stochastic Large Language Model (LLM) agents.

## **Core Objectives**

* **Self-Evolving Closed Loop:** Eliminate human-annotated multi-hop datasets, synthetic dataset generation pipelines, and closed-source teacher APIs. The system bootstraps directly from unannotated Knowledge Graphs through **Symbolically Verifiable Topology Synthesis (SVTS)** and co-evolving **Dual-Graph Self-Play**.  
* **Decoupled Verification vs. Traversal:** Separate exact topology grounding and answer determination from natural language synthesis and policy trajectory search. Deterministic graph tools establish ground truth; LLM agents explore multi-step relational traversals.  
* **Boundary-Aware Curriculum Optimization:** Formulate the synthesis-verification loop so that the question generation policy targets an optimal frontier of task solvability (\$F\_1 \\approx 0.5\$). This automatically schedules training from trivial 1-hop chains to complex multi-anchor intersections.

## **Target Hardware & Local Runtime Constraints**

The architecture is configured for Apple Silicon (specifically M3 with 36 GB Unified Memory) running the native Apple MLX framework (`mlx` and `mlx-lm`).

```
+--------------------------------------------------------------------------+

|                  Unified Memory Budget: 36 GB LPDDR5                     |
|---|
| Allocated: ~20.0 GB                | Dynamic Headroom: ~16.0 GB          |
| - Base Model: Qwen-4-35B-A3B (4-bit| - KV Cache (Sliding Window / GQA)   |
|   MoE, ~3B active params/token)    | - Dual-Graph In-Memory NetworkX     |
| - LoRA Adapters (Proposer & Solver)| - In-Flight Trajectory Activations  |
|   Rank 16, Alpha 32 (~120 MB each) | - GRPO Policy Advantage Buffers     |
+------------------------------------+-------------------------------------+
```

* **Primary Backbone:** `Qwen/Qwen-4-35B-A3B` quantized to 4-bit (`mlx_lm.convert --quantize --q-bits 4`). The sparse Mixture-of-Experts architecture activates \~3 billion parameters per token, ensuring low per-token generation latency while retaining the parameter capacity of a 35B model.  
* **CI/Testbed Fallback:** `Qwen/Qwen-2.5-7B-Instruct` (4-bit, \~4.5 GB memory footprint) configured for deterministic integration runs, continuous integration passes, and functional pipeline validation.

# **2\. Dual-Graph Harness Integration Architecture**

The Graph Harness maintains two synchronized structural tiers, enabling hierarchical planning before fine-grained execution.

```
                    +-------------------------------------+
                    |       Macro Graph (G_macro)         |
                    |   (Ontology Types, Schema Paths)    |
                    +------------------+------------------+
                                       ^
                                       | Bidirectional Mapping
                                       | Phi: G_macro <-> G_micro
                                       v
                    +-------------------------------------+
                    |       Micro Graph (G_micro)         |
                    | (Concrete Entities, Triple Instances|
                    +-------------------------------------+
                                       ^
             +-------------------------+-------------------------+
             |                                                   |
+-------------------------+                         +-------------------------+
|     Proposer Agent      |                         |      Solver Agent       |
|    (pi_theta_proposer)  |                         |    (pi_theta_solver)    |
| Schema-Level Synthesis  |                         | Dual-Level Navigation   |
+-------------------------+                         +-------------------------+
```

## **2.1 Dual-Graph Representation (`GraphHarness`)**

* **Macro / Schema-Level Graph (\$G\_{macro} \= (V\_M, E\_M)\$):**  
  * Nodes (\$V\_M\$): Represent entity types, high-level ontology classes, and domain categories (e.g., `Film`, `Director`, `Location`, `ProductionCompany`).  
  * Edges (\$E\_M\$): Represent valid structural predicates permitted between classes (e.g., `(Film, directed_by, Director)`).  
  * Function: Encapsulates valid transitions, pruning invalid multi-hop combinations before traversing instance spaces.  
* **Micro / Instance-Level Graph (\$G\_{micro} \= (V\_\\mu, E\_\\mu)\$):**  
  * Nodes (\$V\_\\mu\$): Concrete entities with persistent IDs and typed attributes (e.g., `entity:0x889a`, labeled `"Christopher Nolan"`).  
  * Edges (\$E\_\\mu\$): Concrete triple instances \$(s, p, o, \\text{attr})\$ where \$s, o \\in V\_\\mu\$ and \$p \\in E\_M\$.  
* **Bridge Mapping (\$\\Phi: G\_{macro} \\leftrightarrow G\_{micro}\$):**  
  * Downward projection \$\\Phi\_{\\downarrow}(v\_M)\$: Evaluates to the set \${v\_\\mu \\in V\_\\mu \\mid \\text{Type}(v\_\\mu) \= v\_M}\$.  
  * Upward projection \$\\Phi\_{\\uparrow}(v\_\\mu)\$: Evaluates to the ontological type \$v\_M \\in V\_M\$.  
  * Path Projection: A schema path \$\\Pi\_M \= (v\_{M,0}, p\_1, v\_{M,1}, \\dots, p\_k, v\_{M,k})\$ translates directly to a concrete search constraint across \$G\_{micro}\$.

## **2.2 Role Specialization Across the Dual Graph**

* **Proposer Agent (\$\\pi\_{\\theta, \\text{proposer}}\$):**  
  * Operates over \$G\_{macro}\$ and structural subgraphs sampled from \$G\_{micro}\$ where all intermediate and terminal nodes are masked.  
  * Tasked with inspecting local relation semantics and converting abstract structural transitions into coherent, ambiguity-free natural language questions.  
* **Solver Agent (\$\\pi\_{\\theta, \\text{solver}}\$):**  
  * Receives only the natural language question emitted by the Proposer.  
  * Employs \$G\_{macro}\$ to establish high-level search paths and \$G\_{micro}\$ to perform exact, step-by-step entity resolution.  
  * Never accesses the Proposer's internal reasoning tokens, symbolic query paths, or intermediate entity bindings.

## **2.3 Deterministic Tool Interface (Function Calling)**

All agent interaction occurs through strict JSON schemas executed against the `GraphHarness` runtime:

```
{
  "tools": [
    {
      "name": "get_macro_neighbors",
      "description": "Query ontology types and schema predicates connected to a node class in G_macro.",
      "parameters": {
        "type": "object",
        "properties": {
          "node_type": { "type": "string" }
        },
        "required": ["node_type"]
      }
    },
    {
      "name": "get_relations",
      "description": "Inspect distinct relation predicates connected to a concrete entity in G_micro.",
      "parameters": {
        "type": "object",
        "properties": {
          "entity_id": { "type": "string" },
          "direction": { "type": "string", "enum": ["in", "out", "both"], "default": "both" }
        },
        "required": ["entity_id"]
      }
    },
    {
      "name": "get_triples",
      "description": "Fetch concrete 1-hop outgoing or incoming triples for an entity and predicate.",
      "parameters": {
        "type": "object",
        "properties": {
          "entity_id": { "type": "string" },
          "relation": { "type": "string" },
          "direction": { "type": "string", "enum": ["in", "out"], "default": "out" },
          "limit": { "type": "integer", "default": 50 }
        },
        "required": ["entity_id", "relation"]
      }
    },
    {
      "name": "intersect_sets",
      "description": "Compute the exact intersection of two entity ID arrays.",
      "parameters": {
        "type": "object",
        "properties": {
          "set_a": { "type": "array", "items": { "type": "string" } },
          "set_b": { "type": "array", "items": { "type": "string" } }
        },
        "required": ["set_a", "set_b"]
      }
    },
    {
      "name": "submit_answer",
      "description": "Conclude trajectory and submit predicted entity IDs.",
      "parameters": {
        "type": "object",
        "properties": {
          "entity_ids": { "type": "array", "items": { "type": "string" } }
        },
        "required": ["entity_ids"]
      }
    }
  ]
}
```

# **3\. Component Specifications**

## **3.1 Symbolically Verifiable Topology Synthesis (SVTS)**

SVTS generates valid, multi-hop subgraphs and extracts verifiable answer sets directly from graph topology.

### **Canonical Topologies**

The engine supports six canonical structural forms:

```
1. Single-Hop Projection (1p):
   Anchor ---> r1 ---> [Ans]

2. Two-Hop Chain (2p):
   Anchor ---> r1 ---> Mid1 ---> r2 ---> [Ans]

3. Three-Hop Chain (3p):
   Anchor ---> r1 ---> Mid1 ---> r2 ---> Mid2 ---> r3 ---> [Ans]

4. Two-Anchor Intersection (2i):
   Anchor1 ---> r1 ---\
                       +---> [Ans]
   Anchor2 ---> r2 ---/

5. Intersection-then-Projection (ip):
   Anchor1 ---> r1 ---\
                       +---> Mid1 ---> r3 ---> [Ans]
   Anchor2 ---> r2 ---/

6. Projection-then-Intersection (pi):
   Anchor1 ---> r1 ---> Mid1 ---> r2 ---\
                                         +---> [Ans]
   Anchor2 ---> r3 ---------------------/
```

### **Deterministic Synthesis Pipeline**

1. **Schema Sampling:** Sample a valid topological path template over \$G\_{macro}\$. This guarantees that combinations of relations and entity classes are ontologically viable.  
2. **Micro Grounding:** Ground the schema template in \$G\_{micro}\$ by randomly sampling anchor entities that satisfy intermediate and terminal connectivity.  
3. **Gold Answer Extraction:** Convert the grounded topology into a deterministic query.  
   * Neo4j: Executed as parameterized openCypher statements.  
   * In-Memory Engine: Executed as vectorized relational join/intersect calls over NetworkX indexed adjacency maps.  
   * The resulting entity identifiers form the immutable gold answer set \$A\_{gold}\$. If \$\|A\_{gold}\| \= 0\$ or \$\|A\_{gold}\| \> 50\$, the sampled skeleton is discarded.  
4. **Proposer Skeleton Construction:** Construct the masked skeleton passed to the Proposer. Anchor identities and relation types are exposed; intermediate and answer nodes are replaced with structural tokens: `Mid1@<type>`, `Mid2@<type>`, `Ans@<type>`.

## **3.2 Graph Self-Play Loop (Single Backbone, Dual LoRA)**

To maximize memory efficiency on local Apple Silicon, a single `Qwen-4-35B-A3B` model instance remains frozen in unified memory. Task-specific execution is achieved via parameter-efficient LoRA adapters loaded into working memory.

```
+-------------------------------------------------------------------------+
|                  Frozen Base: Qwen-4-35B-A3B (4-bit)                    |
+------------------------------------+------------------------------------+
| Adapter A: Proposer LoRA           | Adapter B: Solver LoRA             |
| - Target: Self-Attn + Router/MoE   | - Target: Self-Attn + Router/MoE   |
| - Rank: 16, Alpha: 32              | - Rank: 16, Alpha: 32              |
| - Role: Question Generation        | - Role: Tool Execution & Traversal |
+------------------------------------+------------------------------------+
```

### **Trajectory Dynamics**

```
[SVTS Generator]
       |
       v (Masked Skeleton + Anchors)
[Proposer Agent (Adapter A)] <---> [Graph Tools (G_micro / G_macro)]
       |
       v (NL Question Only: <question>...</question>)
[Verification Filter] ---> Discard if leaks Ans@, Mid@, or exact IDs
       |
       v (Verified NL Question)
[Solver Agent (Adapter B)] <---> [Graph Tools (get_relations, get_triples, etc.)]
       |
       v (G = 8 Rollouts per Question)
[GRPO Reward Engine] ---> Compute F1(A_pred, A_gold), Path Penalty, Solvability
       |
       +---> Solver Policy Update (GRPO Gradient Step)
       +---> Proposer Policy Update (Curriculum REINFORCE Gradient Step)
```

1. **Proposer Trajectory (\$\\tau\_P\$):**  
   * Context: Input prompt containing the masked topology, revealed anchor entity labels, and local schema context from \$G\_{macro}\$.  
   * Execution: The Proposer may execute up to \$T\_{max} \= 6\$ tool queries (`get_relations`, `get_triples`) to inspect entity naming conventions and edge disambiguations.  
   * Output: Emits `<question>...</question>`.  
   * Sanitization Filter: A regex and token-level scanner invalidates any proposal containing masked token strings (`Mid1@`, `Ans@`) or raw string identifiers matching \$A\_{gold}\$.  
2. **Solver Trajectory (\$\\tau\_S\$):**  
   * Context: Prompted exclusively with the generated `<question>` string.  
   * Execution: Multi-turn tool execution across both \$G\_{macro}\$ and \$G\_{micro}\$. Up to \$T\_{max} \= 8\$ turns are permitted.  
   * Conclusion: Invokes `submit_answer([id1, id2, ...])` to terminate the rollout.  
   * Parallel Rollouts: For each question, the Solver executes \$G \= 8\$ stochastic rollouts (sampling temperature \$\\tau \= 0.7\$) to establish an empirical distribution over predicted solutions.

## **3.3 Reward Formulation & Boundary-Aware Curriculum**

### **Solver Reward Formulation (\$R\_S\$)**

The Solver's reward balances topological precision against trajectory efficiency:

```
R_S = F1(A_pred, A_gold) - P_format - P_step

Where:
                 2 * |A_pred INTERSECT A_gold|
F1(...)      = ---------------------------------
                     |A_pred| + |A_gold|

P_format     = 0.1  (if malformed JSON or invalid tool calls occur)
P_step       = 0.01 * number_of_turns
```

### **Solver Optimization (GRPO)**

Solver updates use Group Relative Policy Optimization (GRPO), eliminating the need for a separate value/critic network in memory:

```
                      1   G
Advantage: A_i = ----------- ( R_{S,i} - Mean({R_S}) )
                 Std({R_S})

Loss:
L_GRPO(theta) = - E [ 1/G * SUM_i ( min( r_i * A_i, clip(r_i, 1-eps, 1+eps) * A_i ) - beta * D_KL(pi_theta || pi_ref) ) ]

Where:
r_i = pi_theta(tau_i) / pi_old(tau_i)
```

### **Proposer Reward Formulation (\$R\_P\$) & Boundary Curriculum**

The Proposer's objective is to synthesize questions along the active frontier of the Solver's capabilities. Let \$\\mu\_S\$ be the empirical mean of Solver \$F\_1\$ scores across the \$G \= 8\$ rollouts for a given question:

\$\$\\mu\_S \= \\frac{1}{G} \\sum\_{i=1}^{G} F\_1(A\_{\\text{pred}, i}, A\_{\\text{gold}})\$\$

The boundary-aware curriculum maps \$\\mu\_S\$ to a Gaussian reward profile centered at \$\\mu\_{\\text{target}} \= 0.5\$ with width \$\\sigma \= 0.25\$:

\$\$R\_P \= \\exp\\left( \- \\frac{(\\mu\_S \- \\mu\_{\\text{target}})^2}{2\\sigma^2} \\right) \\cdot \\mathbb{I}\_{\\text{valid}}\$\$

```
Reward (R_P)
  1.0 +                      * * *
      |                   *         *
  0.5 |                *               *
      |              *                   *
  0.0 +-----------*-------------------------*-----------+
      0.0       0.25        0.50          0.75        1.0
     Trivial             Target Zone               Trivial
   (Unsolvable)       (Max Gradient)             (Mastered)
```

* **Behavior at Extremes:** If \$\\mu\_S \\to 1.0\$, the question is trivial and provides negligible gradient signal to the Solver; \$R\_P \\to 0.135\$. If \$\\mu\_S \\to 0.0\$, the question is ambiguous or impossible; \$R\_P \\to 0.135\$. Peak reward (\$R\_P \= 1.0\$) is achieved when the Solver succeeds on roughly half of its rollouts (\$\\mu\_S \= 0.5\$).  
* **Curriculum Shift:** Early in training, simple 1-hop and 2-hop chains yield \$\\mu\_S \\approx 0.5\$, providing high reward. As the Solver masters these topologies (\$\\mu\_S \\to 1.0\$), the Proposer is penalized for generating them and shifts probability mass toward higher-order intersections (`2i`, `ip`, `pi`) to maximize \$R\_P\$.  
* **Optimization:** Proposer weights are optimized via REINFORCE with an exponential moving average baseline (\$b\_t \= 0.9 b\_{t-1} \+ 0.1 R\_P\$):

\$\$\\nabla\_\\theta \\mathcal{J}*P(\\theta) \= \\mathbb{E}\\left\[ \\nabla*\\theta \\log \\pi\_\\theta(\\tau\_P) \\cdot (R\_P \- b) \\right\]\$\$

# **4\. Repository Structure & File Layout**

```
graph-harness-eog/
├── pyproject.toml
├── configs/
│   ├── eog_qwen4_35b.yaml
│   └── eog_qwen2.5_7b_dev.yaml
├── src/
│   ├── harness/
│   │   ├── __init__.py
│   │   ├── dual_graph.py
│   │   └── tools.py
│   ├── svts/
│   │   ├── __init__.py
│   │   ├── topologies.py
│   │   └── topology_sampler.py
│   ├── agents/
│   │   ├── __init__.py
│   │   ├── mlx_runner.py
│   │   ├── proposer.py
│   │   └── solver.py
│   └── training/
│       ├── __init__.py
│       ├── grpo_trainer.py
│       ├── reinforce_proposer.py
│       └── loop.py
└── tests/
    ├── conftest.py
    ├── test_dual_graph.py
    ├── test_svts.py
    ├── test_tools.py
    └── test_agent_trajectories.py
```

## **Module Specifications**

### **`pyproject.toml`**

```
[build-system]
requires = ["setuptools>=61.0"]
build-backend = "setuptools.build_meta"

[project]
name = "graph-harness-eog"
version = "0.1.0"
description = "Evolve-on-Graph (EoG) Dual-Graph Harness with MLX Local Acceleration"
authors = [{ name = "Adaptive Systems Architect" }]
requires-python = ">=3.11"
dependencies = [
    "mlx>=0.22.0",
    "mlx-lm>=0.21.0",
    "networkx>=3.2.1",
    "pydantic>=2.6.0",
    "neo4j>=5.18.0",
    "pyyaml>=6.0.1",
    "numpy>=1.26.0",
    "pytest>=8.0.0"
]
```

### **`configs/eog_qwen4_35b.yaml`**

```
runtime:
  seed: 42
  device: "mlx"
  model_id: "Qwen/Qwen-4-35B-A3B-4bit"
  fallback_model_id: "Qwen/Qwen-2.5-7B-Instruct-4bit"
  max_unified_memory_gb: 34.0

lora:
  r: 16
  lora_alpha: 32
  lora_dropout: 0.05
  target_modules:
    - "q_proj"
    - "k_proj"
    - "v_proj"
    - "o_proj"
    - "gate_proj"
    - "up_proj"
    - "down_proj"

agents:
  proposer:
    max_turns: 6
    temperature: 0.4
    top_p: 0.9
  solver:
    max_turns: 8
    rollouts_per_question: 8
    temperature: 0.7
    top_p: 0.95

training:
  grpo_epsilon_clip: 0.2
  kl_beta: 0.02
  lr_solver: 1.0e-5
  lr_proposer: 2.0e-5
  weight_decay: 0.01
  gradient_accumulation_steps: 4
  curriculum:
    mu_target: 0.5
    sigma: 0.25
```

### **`src/harness/dual_graph.py`**

Defines the `DualGraphStore` interface alongside the in-memory NetworkX implementation and Neo4j Cypher adapter.

```py
from typing import Protocol, Any, Dict, List, Set, Tuple
import networkx as nx

class DualGraphStore(Protocol):
    def get_macro_neighbors(self, node_type: str) -> List[Dict[str, Any]]: ...
    def get_relations(self, entity_id: str, direction: str = "both") -> List[str]: ...
    def get_triples(self, entity_id: str, relation: str, direction: str = "out", limit: int = 50) -> List[Tuple[str, str, str]]: ...
    def get_entity_type(self, entity_id: str) -> str: ...
    def execute_cypher(self, query: str, params: Dict[str, Any] = None) -> List[Dict[str, Any]]: ...

class NetworkXDualGraph(DualGraphStore):
    def __init__(self, g_macro: nx.MultiDiGraph, g_micro: nx.MultiDiGraph):
        self.g_macro = g_macro
        self.g_micro = g_micro
        self._type_index: Dict[str, Set[str]] = {}
        self._rebuild_indices()

    def _rebuild_indices(self) -> None:
        self._type_index.clear()
        for node, attrs in self.g_micro.nodes(data=True):
            ntype = attrs.get("type", "Unknown")
            self._type_index.setdefault(ntype, set()).add(node)

    def get_macro_neighbors(self, node_type: str) -> List[Dict[str, Any]]:
        if node_type not in self.g_macro:
            return []
        results = []
        for _, target, key, data in self.g_macro.out_edges(node_type, data=True, keys=True):
            results.append({"neighbor_type": target, "relation": data.get("relation", key), "direction": "out"})
        for source, _, key, data in self.g_macro.in_edges(node_type, data=True, keys=True):
            results.append({"neighbor_type": source, "relation": data.get("relation", key), "direction": "in"})
        return results

    def get_relations(self, entity_id: str, direction: str = "both") -> List[str]:
        if entity_id not in self.g_micro:
            return []
        rels = set()
        if direction in ("out", "both"):
            for _, _, _, data in self.g_micro.out_edges(entity_id, data=True, keys=True):
                rels.add(data.get("relation"))
        if direction in ("in", "both"):
            for _, _, _, data in self.g_micro.in_edges(entity_id, data=True, keys=True):
                rels.add(data.get("relation"))
        return sorted(list(rels))

    def get_triples(self, entity_id: str, relation: str, direction: str = "out", limit: int = 50) -> List[Tuple[str, str, str]]:
        if entity_id not in self.g_micro:
            return []
        triples = []
        if direction == "out":
            for _, tgt, _, data in self.g_micro.out_edges(entity_id, data=True, keys=True):
                if data.get("relation") == relation:
                    triples.append((entity_id, relation, tgt))
                    if len(triples) >= limit:
                        break
        elif direction == "in":
            for src, _, _, data in self.g_micro.in_edges(entity_id, data=True, keys=True):
                if data.get("relation") == relation:
                    triples.append((src, relation, entity_id))
                    if len(triples) >= limit:
                        break
        return triples

    def get_entity_type(self, entity_id: str) -> str:
        return self.g_micro.nodes.get(entity_id, {}).get("type", "Unknown")

    def execute_cypher(self, query: str, params: Dict[str, Any] = None) -> List[Dict[str, Any]]:
        raise NotImplementedError("Direct Cypher execution requires Neo4jDualGraph adapter.")
```

### **`src/harness/tools.py`**

Encapsulates Pydantic validation schemas and execution dispatch.

```py
from typing import List, Literal, Union, Dict, Any
from pydantic import BaseModel, Field

class GetMacroNeighborsArgs(BaseModel):
    node_type: str = Field(..., description="Ontology class name in G_macro")

class GetRelationsArgs(BaseModel):
    entity_id: str = Field(..., description="Concrete entity identifier in G_micro")
    direction: Literal["in", "out", "both"] = "both"

class GetTriplesArgs(BaseModel):
    entity_id: str = Field(..., description="Concrete entity identifier in G_micro")
    relation: str = Field(..., description="Relation predicate")
    direction: Literal["in", "out"] = "out"
    limit: int = Field(50, ge=1, le=200)

class IntersectSetsArgs(BaseModel):
    set_a: List[str]
    set_b: List[str]

class SubmitAnswerArgs(BaseModel):
    entity_ids: List[str]

class ToolExecutor:
    def __init__(self, graph_store: Any):
        self.store = graph_store

    def dispatch(self, tool_name: str, arguments: Dict[str, Any]) -> Any:
        if tool_name == "get_macro_neighbors":
            args = GetMacroNeighborsArgs(**arguments)
            return self.store.get_macro_neighbors(args.node_type)
        elif tool_name == "get_relations":
            args = GetRelationsArgs(**arguments)
            return self.store.get_relations(args.entity_id, args.direction)
        elif tool_name == "get_triples":
            args = GetTriplesArgs(**arguments)
            return self.store.get_triples(args.entity_id, args.relation, args.direction, args.limit)
        elif tool_name == "intersect_sets":
            args = IntersectSetsArgs(**arguments)
            return sorted(list(set(args.set_a).intersection(set(args.set_b))))
        elif tool_name == "submit_answer":
            args = SubmitAnswerArgs(**arguments)
            return {"status": "submitted", "answer_set": sorted(list(set(args.entity_ids)))}
        raise ValueError(f"Unknown tool function: {tool_name}")
```

### **`src/svts/topology_sampler.py`**

Generates grounded subgraphs, masked skeletons, and exact gold answer sets.n  
import random  
from typing import Dict, Any, List, Set, Optional  
from dataclasses import dataclass  
from src.harness.dual\_graph import DualGraphStore

@dataclass  
class GroundedTopology:  
topology\_type: str  
anchors: Dict\[str, str\]  
relations: Dict\[str, str\]  
gold\_answers: Set\[str\]  
masked\_skeleton: str

class SVTSSampler:  
def **init**(self, store: DualGraphStore):  
self.store \= store  
self.supported\_topologies \= \["1p", "2p", "3p", "2i", "ip", "pi"\]

```
def sample_2p(self, max_attempts: int = 100) -> Optional[GroundedTopology]:
    for _ in range(max_attempts):
        candidates = getattr(self.store, "_type_index", {})
        all_entities = [e for group in candidates.values() for e in group]
        if not all_entities:
            return None
        anchor = random.choice(all_entities)
        r1_list = self.store.get_relations(anchor, direction="out")
        if not r1_list:
            continue
        r1 = random.choice(r1_list)
        triples_1 = self.store.get_triples(anchor, r1, direction="out")
        if not triples_1:
            continue
        mid1 = random.choice(triples_1)[2]
        r2_list = self.store.get_relations(mid1, direction="out")
        if not r2_list:
            continue
        r2 = random.choice(r2_list)
        gold_triples = self.store.get_triples(mid1, r2, direction="out")
        gold_set = {t[2] for t in gold_triples}
        if 1 <= len(gold_set) <= 50:
            mid_type = self.store.get_entity_type(mid1)
            ans_type = self.store.get_entity_type(next(iter(gold_set)))
            skeleton = f"({anchor}) -[:{r1}]-> (Mid1@{mid_type}) -[:{r2}]-> (Ans@{ans_type})"
            return GroundedTopology(
                topology_type="2p",
                anchors={"Anchor1": anchor},
                relations={"r1": r1, "r2": r2},
                gold_answers=gold_set,
                masked_skeleton=skeleton
            )
    return None

def sample(self, topology_type: str) -> Optional[GroundedTopology]:
    if topology_type == "2p":
        return self.sample_2p()
    raise NotImplementedError(f"Topology {topology_type} compilation implemented in module extension.")
```

````

#### `src/agents/mlx_runner.py`
Provides local MLX execution and adapter swapping.

```python
import mlx.core as mx
from mlx_lm import load, generate
from typing import Dict, Any, List

class MLXDualAdapterEngine:
    def __init__(self, model_id: str):
        self.model, self.tokenizer = load(model_id)
        self.adapters: Dict[str, Dict[str, mx.array]] = {}
        self.active_adapter: str = "base"

    def register_adapter(self, adapter_name: str, adapter_weights: Dict[str, mx.array]):
        self.adapters[adapter_name] = adapter_weights

    def switch_adapter(self, adapter_name: str):
        if adapter_name not in self.adapters and adapter_name != "base":
            raise ValueError(f"Adapter {adapter_name} not loaded.")
        if adapter_name == self.active_adapter:
            return
        weights = self.adapters.get(adapter_name, {})
        self.model.update(weights)
        self.active_adapter = adapter_name

    def generate(self, prompt: str, max_tokens: int = 512, temperature: float = 0.0) -> str:
        return generate(
            self.model,
            self.tokenizer,
            prompt=prompt,
            max_tokens=max_tokens,
            temp=temperature,
            verbose=False
        )
````

### **`src/training/grpo_trainer.py`**

Executes group advantage normalization and MLX LoRA weight updates.

```py
import mlx.core as mx
import mlx.nn as nn
import numpy as np
from typing import List, Dict, Any

class GRPOTrainer:
    def __init__(self, model: nn.Module, eps_clip: float = 0.2, kl_beta: float = 0.02):
        self.model = model
        self.eps_clip = eps_clip
        self.kl_beta = kl_beta

    def compute_advantages(self, rewards: List[float]) -> np.ndarray:
        r = np.array(rewards, dtype=np.float32)
        mean = np.mean(r)
        std = np.std(r) + 1e-8
        return (r - mean) / std

    def loss_fn(self, logprobs: mx.array, old_logprobs: mx.array, advantages: mx.array, ref_logprobs: mx.array) -> mx.array:
        ratio = mx.exp(logprobs - old_logprobs)
        clipped_ratio = mx.clip(ratio, 1.0 - self.eps_clip, 1.0 + self.eps_clip)
        surr1 = ratio * advantages
        surr2 = clipped_ratio * advantages
        policy_loss = -mx.mean(mx.minimum(surr1, surr2))
        kl_div = mx.mean(mx.exp(ref_logprobs) * (ref_logprobs - logprobs))
        return policy_loss + self.kl_beta * kl_div
```

# **5\. Step-by-Step Implementation Plan for Coding Agent**

Follow these sequential milestones. Each milestone includes explicit acceptance criteria and validation commands to verify functionality before moving forward.

```
+-------------------------------------------------------------------------+
|                  5-Stage Deterministic Implementation Plan              |
+-------------------------------------------------------------------------+
| Milestone 1: Dual-Graph Substrate & Tool Sandbox Validation             |
|              -> NetworkX Dual Graph, Typed Tools, Pydantic Schema       |
+-------------------------------------------------------------------------+
| Milestone 2: Deterministic SVTS Engine & Graph Query Verifier           |
|              -> Grounding 1p-pi Topologies, Masking, Gold Set Extraction|
+-------------------------------------------------------------------------+
| Milestone 3: MLX Unified Memory Harness & Tool Call Execution Agent     |
|              -> Hot-swapping Adapters, Multi-turn Parser, Rollouts      |
+-------------------------------------------------------------------------+
| Milestone 4: Reward Engine & GRPO Solver Policy Loop                    |
|              -> Exact F1 Evaluation, Group Normalization, Backprop      |
+-------------------------------------------------------------------------+
| Milestone 5: Boundary Curriculum & Proposer Self-Play Loop              |
|              -> Gaussian Solvability Reward, End-to-End Orchestration   |
+-------------------------------------------------------------------------+
```

## **Milestone 1: Dual-Graph Substrate & Tool Sandbox Validation**

* **Objective:** Establish the foundational data models, dual-graph NetworkX containers, and deterministic tool dispatch sandbox.  
* **Tasks:**  
  1. Implement `DualGraphStore` protocol and `NetworkXDualGraph` in `src/harness/dual_graph.py`.  
  2. Implement Pydantic tool models and `ToolExecutor` in `src/harness/tools.py`.  
  3. Ensure all graph mutation and inspection methods handle missing keys, cycles, and isolated nodes without raising unhandled exceptions.  
* **Acceptance Criteria:**  
  * 100% test coverage across tool schema serialization, deserialization, and sandbox execution.  
  * Deterministic set operations for `intersect_sets` matching exact set logic.  
* **Verification Command:**

```
pytest tests/test_dual_graph.py tests/test_tools.py -v
```

## **Milestone 2: Deterministic SVTS Engine & Graph Query Verifier**

* **Objective:** Implement topology generation for all six structural forms (`1p`, `2p`, `3p`, `2i`, `ip`, `pi`) and verify answer sets against the instance graph.  
* **Tasks:**  
  1. Complete topology path generators in `src/svts/topology_sampler.py`.  
  2. Build topology masking logic that redacts intermediate nodes (`Mid@`) and answers (`Ans@`) while retaining relation types and anchor node IDs.  
  3. Add constraint checks verifying that \$1 \\le \|A\_{gold}\| \\le 50\$.  
* **Acceptance Criteria:**  
  * Skeletons never leak gold answers or intermediate node identities.  
  * Answer sets generated by the sampler match explicit manual subgraph traversals.  
* **Verification Command:**

```
pytest tests/test_svts.py -v -k "test_grounded_answer_set_integrity"
```

## **Milestone 3: MLX Unified Memory Harness & Tool Call Execution Agent**

* **Objective:** Configure the local MLX runtime with memory caps and implement multi-turn tool interaction loops.  
* **Tasks:**  
  1. Implement `MLXDualAdapterEngine` in `src/agents/mlx_runner.py` with dynamic weight updating.  
  2. Implement the multi-turn Solver loop in `src/agents/solver.py`, handling step tracking, tool dispatch, and observation formatting.  
  3. Implement the Proposer loop in `src/agents/proposer.py` with output filtering that drops trajectories leaking masked tokens.  
* **Acceptance Criteria:**  
  * Unified memory footprint stays below 24 GB when running under 4-bit quantization.  
  * Tool calls successfully parse function arguments from generated responses and return valid JSON observations.  
* **Verification Command:**

```
pytest tests/test_agent_trajectories.py -v -s
```

## **Milestone 4: Reward Engine & GRPO Solver Policy Loop**

* **Objective:** Implement exact Set F1 calculation, format/step penalty enforcement, and GRPO advantage normalization.  
* **Tasks:**  
  1. Build the evaluation reward calculator computing \$F\_1\$, \$P\_{format}\$, and \$P\_{step}\$.  
  2. Implement `GRPOTrainer` in `src/training/grpo_trainer.py`.  
  3. Validate that advantage normalization produces a mean of zero and unit variance across the \$G \= 8\$ rollout group.  
* **Acceptance Criteria:**  
  * Solver weights successfully update using MLX value-and-grad transforms without memory leaks across multi-step iterations.  
* **Verification Command:**

```
pytest tests/test_training_loss.py -v -k "test_grpo_advantage_normalization"
```

## **Milestone 5: Boundary Curriculum & Proposer Self-Play Loop**

* **Objective:** Connect the Proposer and Solver into a closed-loop training routine with boundary-aware rewards.  
* **Tasks:**  
  1. Implement the Gaussian solvability reward calculation (\$\\mu\_{\\text{target}} \= 0.5\$, \$\\sigma \= 0.25\$) in `src/training/reinforce_proposer.py`.  
  2. Implement the end-to-end driver loop in `src/training/loop.py` that alternates between Proposer question generation, Solver rollout collection, and policy optimization steps.  
  3. Add checkpoint saving for LoRA weights and rolling metrics tracking (\$F\_1\$ scores, proposal acceptance rate, topology distribution).  
* **Acceptance Criteria:**  
  * When Solver performance on simple chains exceeds \$\\mu\_S \> 0.85\$, the Proposer receives lower reward, shifting generation toward complex multi-hop topologies (`2i`, `ip`, `pi`).  
* **Verification Command:**

```
python -m src.training.loop --config configs/eog_qwen4_35b.yaml --dry-run
pytest tests/ -v --maxfail=1
```

