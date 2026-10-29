# Recall@K Comparison — 100-shot Gallery, 28 Queries

| Method | R@1 | R@3 | R@5 |
|---|---|---|---|
| SigLIP (google/siglip-base-patch16-224) | 0.212 | 0.432 | 0.546 |
| CLIP (openai/clip-vit-base-patch32) | 0.185 | 0.578 | 0.674 |
| OWLv2 (google/owlv2-base-patch16-ensemble) | 0.036 | 0.089 | 0.188 |
| Grounding DINO (IDEA-Research/grounding-dino-tiny) | 0.018 | 0.045 | 0.062 |

All methods evaluated on the identical 100-shot gallery (first 100 shots
from the 799-shot VSPD test pool) and the corresponding 28 queries, on GPU
(NVIDIA GTX 1080).
