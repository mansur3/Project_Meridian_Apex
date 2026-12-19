# LinkedIn post and presentation: "Not every problem needs an AI chatbot"

| File | What it is |
|---|---|
| `Meridian_LinkedIn_Workflow_1080x1350.png` | The LinkedIn image (4:5). Problem, workflow, why not a chatbot, tech stack. |
| `Meridian_Detailed_Poster_1080.png` | Taller version that adds the four problems and the verified results. |
| `Meridian_Not_Every_Problem_Needs_a_Chatbot.pptx` | 15-slide presentation with speaker notes. Text, tables and charts are native and editable. |
| `Meridian_Not_Every_Problem_Needs_a_Chatbot.pdf` | The same deck as a PDF (for a LinkedIn document post). |
| `image_generation_prompt.md` | Prompt for an image generator, a short variant, the fact sheet and a do-not-claim list. |
| `linkedin_post_text.md` | Caption, first comment and alt text. |
| `src/` | Generators: `build_infographic.py`, `build_slide_images.py`, `build_deck.py`. |
| `assets/logos/` | Technology logos (Simple Icons, CC0). |
| `slides_img/` | Diagram and screenshot images used in the deck. |

Deck outline: 1 Title, 2 four problems, 3 diagnosis, 4 the proposal and the veto, 5-6 the workflow by domain, 7 decision map, 8 six reasons, 9 where AI belongs and the code proof, 10 cost and speed, 11 results, 12 people stay in charge, 13 architecture and stack, 14 honest limits, 15 takeaway.

Regenerate:
```
python src/build_infographic.py          # writes the two infographic HTML files
python src/build_slide_images.py         # writes the deck's diagram HTML
uv run --no-project --with python-pptx --with pillow python src/build_deck.py
```
The HTML files are rendered to PNG with a headless browser at 2x. All numbers come from `meridian_solution/reports/run_report.md` and the case-study documents; the data is a fictional training dataset.
