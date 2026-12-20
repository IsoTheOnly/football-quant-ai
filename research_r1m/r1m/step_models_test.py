import json, gzip, time
import numpy as np, pandas as pd
from r1m import models
m = pd.read_pickle("out/matches.pkl"); f = pd.read_pickle("out/features.pkl")
mr = pd.DataFrame(json.load(gzip.open("../data/research/model_rows.json.gz"))["rows"])
t = time.time(); res, P, ref = models.run(m, f, mr, test=True); res["secondes"] = round(time.time() - t)
json.dump(res, open("out/models_test.json", "w"), ensure_ascii=False, indent=1)
te = (m.role == "test").to_numpy()
pd.DataFrame({k: list(map(tuple, np.round(v[te], 5))) for k, v in P.items()}).assign(mid=m.mid[te].values, res=m.res[te].values).to_csv("out/predictions_test.csv.gz", index=False)
print("ok", res["secondes"])
