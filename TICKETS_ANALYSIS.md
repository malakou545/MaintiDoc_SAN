# TICKETS_ANALYSIS — MaintiDoc

## Tickets de développement

**Aucun ticket de développement trouvé** : pas de Jira/Linear/Issues dans le
dépôt, pas de `TODO`/`FIXME` structurés exploités, pas de docs/conversations.
Les « étapes 1-7 » des messages de commit (`2638371` → `dac26fe`) tiennent
lieu de plan de projet, pas de tickets formels.

## Tickets métier (données, pas des tickets de dev)

Source : `backend/data/mcp/maintidoc_mcp.db` (table `tickets`) + seed
dans `mcp_servers.py`. Ce sont des **tickets de maintenance SAN** créés via
le flux approbation — pas des tickets de suivi du projet.

| ID | Titre | Objectif | Statut | Créé par |
|---|---|---|---|---|
| TCK-C0DA2C12 | « Test ticket » | test unitaire du serveur MCP | open | alice (test) |
| TCK-F4166F79 | « Crée un ticket pour remplacer le disque SAN-VX5000-DSK-07 en panne » | escalade hot-swap + rebuild RAID | open | tech1, approuvé par admin1 (APR-8AAF57FD) |
| TCK-26F89701 | « Crée un ticket pour le disque SAN-VX5000-DSK-0721:27… » | question firmware/compatibilité (titre dupliqué parasite) | open | tech1, approuvé par tech1 (APR-CA866966) |

### Exécution type (TCK-F4166F79)

- **Input** : question utilisateur contenant « ticket »/« remplacer » →
  `node_generate` détecte `wants_action` (`graph.py:135-143`).
- **Processing** : `node_approval_request` (`graph.py:146`) appelle MCP
  `request_approval` → `interrupt()` (`graph.py:167`) met le graphe en
  pause ; `POST /api/query/resume` (`main.py:166`) avec `approved=true`
  et approbateur = identité du token → `resolve_approval` → `node_ticket`
  (`graph.py:194`) appelle `create_ticket` avec `idempotency_key` =
  `sha256(user|question)[:24]` (`graph.py:~210`).
- **Output** : ligne `tickets` (status `open`) + `page_refs` JSON
  `["doc.pdf#pN"]` + réponse `ticket_id` à l'utilisateur.
- **Fonctions clés** : `create_ticket` (`mcp_servers.py:186`, idempotence
  par index unique `idx_tickets_idem`), `resolve_approval`
  (`mcp_servers.py:288`, `WHERE status='pending'` → une seule décision).
- **Tests** : `tests/test_approval_gate.py`, `test_mcp_tools.py` —
  interrupt prouvé, ticket uniquement après accord.
- **Statut** : **implémenté + testé + vérifié en live** (demo_check.py :
  `TCK-F4166F79` créé après approbation).

### Entités liées

| Table | Contenu | Seed |
|---|---|---|
| `approvals` | 15 demandes (`APR-*`), actions `escalate_medical_inquiry` (nom legacy médical), statuts pending/approved/rejected | non |
| `equipment` | 5 équipements VX-5000 (contrôleurs, disque HS, alim, ventilo) | `SAN_EQUIPMENT` `mcp_servers.py:64` |
| `interventions` | 4 interventions (INT-0001→0004) | `SAN_INTERVENTIONS` `mcp_servers.py:72` |
| `history` | log Q/R par utilisateur | `log_query` `mcp_servers.py:110` |

**Limite connue** : `action='escalate_medical_inquiry'` est un vestige du
domaine médical d'origine — le libellé n'a pas été renommé pour le SAN
(cosmétique, mais visible dans `/api/approvals` et la table).
