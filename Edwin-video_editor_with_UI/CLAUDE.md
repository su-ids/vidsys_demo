# Narrative Video Synthesis — Project Guidelines

## Project context
- We are building a system that takes a plain-language story and automatically produces a short video by retrieving and assembling real clips from a video library
- The pipeline has four stages: Plan, Query and Retrieve, Timeline, and Render
- The LLM writes one query expression per beat and an engine executes it

## Code conventions
- Use Python 3.13
- All required packages are listed in `requirements.txt` — install them before running any script
- Use snake_case for variable and function names
- Use UPPER_CASE for constants
- All Python scripts go in `src/`
- All data files go in `data/`
- All rendered videos go in `output/`
- No model training — use off-the-shelf models and APIs only

## Data rules
- All clips must come from openly licensed sources such as Pexels, Pixabay, or ActivityNet Captions
- Always save source URL and license in `metadata.csv` for every clip
- Never commit raw video files to git
- Never commit the `.env` file

## Naming conventions
- Python files — snake_case, e.g. `download_clips.py`
- Clip files — `{source}_{number}.mp4`, e.g. `pexels_001.mp4`, `pixabay_001.mp4`
- Source details for every clip must be recorded in `metadata.csv`

## API keys
- Never hardcode API keys in any script
- Always store keys in a `.env` file at the project root
- Never commit the `.env` file to git
