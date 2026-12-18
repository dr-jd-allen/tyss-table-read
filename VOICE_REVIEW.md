# Review voice directions before rendering

Drag one or more adapted Studio Markdown scripts or their folder onto **Review voice directions.bat** in the checkout. Use a folder with scripts directly inside it. The report opens locally in a browser. The script uses Studio's Python environment and PyYAML. From the backend directory you can also run:

    python voice_map.py --open "path to adapted scripts"

The report and suggestions.json contain manuscript text. They remain in a new local temporary folder printed at launch. Delete the folder after review. No API calls, audio generation, or changes to Studio, scripts or cast settings.

## What to look for

Start with repeated unmapped or mixed cues for a single speaker. Open a group to compare the lines. If an existing performance fits by ear, add the phrase to that prototype in a personal copy of backend/voice_map.json. If none fits, audition a different recording before adding a new prototype. There is no per-character limit. Pass a personal map with --map PATH.

The starting vocabulary proposes labels for the 17 Phase 1 prototypes. It describes intended deliveries and does not verify local clip IDs, file availability, or current renderer decisions. Each speaker has independent phrases. Other speakers are skipped. Only direct matches to a full normalized direction count as matched. Partial, ambiguous, negated and unknown cues go to review. Untagged dialogue gets the default. No inference from dialogue, scene history or raw prose. Studio's parser determines which cues are visible.

For integration, compare rows with actual render metadata by chapter and turn ID. Log selected clip, configuration, source of direction, manual override, and fallback reason at synthesis time. Keep explicit casting choices authoritative. A suggested match alone never changes the audio.

Run tests from backend with python -m unittest discover -s tests -p test_voice_map.py
