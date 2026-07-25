"""Shared object/attribute vocabularies for the ClipSet query layer.

These are the only object/attribute values that with_object()/
with_attribute() can ever match against, since tag_shots_clip.py only
tags shots with labels drawn from these lists. plan_beats.py must only
compose queries using these exact values -- anything else guarantees
zero matches. Kept in its own module (no torch/transformers import) so
plan_beats.py can use it without pulling in heavy ML deps just to read
a couple of lists.
"""

# Fixed vocabulary, picked for VSPD's BBC/Attenborough-style documentary
# footage rather than a generic object list.
OBJECT_VOCAB = [
    "person", "group of people", "animal", "bird", "insect", "fish",
    "mammal", "predator", "reptile", "water", "ocean", "river", "lake",
    "forest", "tree", "mountain", "desert", "ice", "snow", "sky", "cloud",
    "sunset", "sunrise", "vehicle", "car", "boat", "building", "city street",
    "grass", "rock",
]

ATTRIBUTE_VOCAB = {
    "time_of_day": ["day", "night", "dawn or dusk"],
    "shot_type": ["close-up shot", "wide shot", "aerial shot"],
    "camera_motion": ["static camera shot", "moving or tracking camera shot"],
}
