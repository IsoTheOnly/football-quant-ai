#!/usr/bin/env bash
# Reproduit toute la campagne Road to 1 M€ depuis un environnement vierge (données gratuites football-data.co.uk).
set -euo pipefail
cd "$(dirname "$0")"
pip install -r requirements.txt
mkdir -p out cache
python3 -c "from r1m import data, audit; import json; m = data.load('cache'); m.to_pickle('out/matches.pkl'); json.dump(audit.run(m), open('out/audit.json', 'w'), ensure_ascii=False, indent=1, default=str)"
python3 -c "from r1m import features; import pandas as pd; features.build(pd.read_pickle('out/matches.pkl')).to_pickle('out/features.pkl')"
# probabilités du modèle Dixon-Coles de production rejoué sans fuite (Node.js, dépôt parent) : node ../tools/research/model_rows.js <cache>
python3 -m r1m.step_models        # modèles et variables, développement
python3 -m r1m.campaign           # règles de tickets, gel SHA-256, test unique 2025-26, parcours, bootstrap, contre-tests
python3 -m r1m.step_models_test   # modèles figés évalués sur 2025-26
python3 -m r1m.report             # rapport PDF et exports
python3 -m r1m.campaign2         # campagne complémentaire : une ou deux sélections
python3 -m r1m.report2

python3 -m r1m.campaign3         # campagne finale : audit, reproduction, mathématiques, validation I3/I4 gelée, événements rares, risque
python3 -m r1m.report3
python3 -m pytest -q tests
