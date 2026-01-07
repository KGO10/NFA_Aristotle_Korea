from sentence_transformers import SentenceTransformer
import numpy as np

model = SentenceTransformer('paraphrase-multilingual-MiniLM-L12-v2')

texts = [
    "Anna Persson är VD för bolaget.",
    "Företagets chef heter Anna Persson.",
    "Bolaget grundades 1998."
]

emb = model.encode(texts)

target = "Vem är VD?"
t_emb = model.encode([target])[0]

scores = [
    np.dot(t_emb, v) / (np.linalg.norm(t_emb) * np.linalg.norm(v))
    for v in emb
]

best = np.argmax(scores)
print("Best:", best, texts[best], scores[best])
