"""Builds data/eval/answer_set.jsonl: the verification set for END-TO-END answer quality.

For 32 questions of the TEST split, stratified by question type, the SME (subject matter expert:
the author of the Urpaq guides) wrote the expected answer as atomic KEY FACTS, copied from the guide
pages listed in `source`. The answer judge checks every key fact in the system's answer and gives an
SME-style score 0-5 (0 = fully wrong ... 4 = acceptable, 5 = fully correct).

Run:  python data/eval/build_answer_set.py
"""
import json
from pathlib import Path

# id -> (key facts, source pages in the guide)
ANSWERS = {
    # direct
    "b042": (["each student presents for 3 minutes",
              "shows the website and answers a question from the mentor"], "Web RU p.25 (lesson 18)"),
    "b063": (["background music at about 30% volume",
              "music must be quieter than the sound effects (effects ~100%), it must not drown them out"],
             "Game Dev RU p.14 (lesson 9)"),
    "b069": (["the mini-project is passed with at least 6 points out of 8"], "Game Dev RU p.18 (lesson 12)"),
    "b095": (["Who and where", "What happened", "What the hero did", "It got worse", "How it ended"],
             "AI creativity RU p.12 (lesson 7)"),
    "b053": (["without «forever» the touch check runs only once, at the start, and never again",
              "the «if touching» check must be placed inside a «forever» loop"], "Game Dev RU p.8 (lesson 4)"),
    # paraphrase
    "b001": (["recommended age for Web development is 11-16 years"], "Web RU p.1 (overview)"),
    "b007": (["the image did not load: check the src attribute (the path / file name of the picture)",
              "alt is the text shown instead of the picture when it does not load"], "Web RU p.7 (lesson 3)"),
    "b045": (["recommended age for Game Dev is 9-14 years"], "Game Dev RU p.1 (overview)"),
    "b081": (["recommended age for AI creativity is 8-13 years"], "AI creativity RU p.1 (overview)"),
    "b121": (["Urpaq is a free online school (studying is free)"], "every guide p.1 (overview)"),
    # typo
    "b034": (["the value of an input field (input.value) is always a string, so \"2\" + 2 gives \"22\"",
              "convert it to a number with Number()"], "Web RU p.19 (lesson 13)"),
    "b047": (["the first game is «Собери яблоки» (Collect the apples)"], "Game Dev RU p.5 (lesson 1)"),
    "b078": (["use the three-questions method",
              "what should happen? what actually happens?",
              "in which block is the difference?"], "Game Dev RU p.22 (lesson 16)"),
    "b094": (["use the same «portrait phrase» (the description of the hero) in every prompt",
              "copy the beginning of the prompt and change only the end (the scene)"],
             "AI creativity RU p.11 (lesson 6)"),
    # kk
    "b023": (["add the meta viewport tag", "give images max-width: 100%",
              "add a media query (768px) so menu and cards go into a column"], "Web RU p.14-15 (lesson 9)"),
    "b057": (["create a variable «score» (счёт)", "set the score to 0 at the start",
              "change the score by 1 when an item is collected"], "Game Dev RU p.9 (lesson 5)"),
    "b077": (["use the three-questions method: what should happen and what actually happens",
              "find the block where the difference is, then fix it"], "Game Dev RU p.22-23 (lesson 16)"),
    "b082": (["the AI creativity track has 16 lessons"], "AI creativity RU/KK p.1 (overview)"),
    "b014": (["border-radius makes rounded corners", "box-shadow makes the shadow"], "Web RU p.10 (lesson 5)"),
    # kk_plain
    "b011": (["put the <link> line from Google Fonts into <head>",
              "write the font name in font-family in CSS"], "Web RU p.8-9 (lesson 4)"),
    "b071": (["a «Play» button sprite: when this sprite is clicked -> broadcast «start»",
              "on «start» the menu hides and the game / player shows"], "Game Dev RU p.19 (lesson 13)"),
    "b087": (["what is needed", "about what", "how", "how much / how many"], "AI creativity RU p.6 (lesson 2)"),
    # en
    "b002": (["15 lessons out of 18", "a final project with at least 17 points out of 25"],
             "Web RU p.4 (overview)"),
    "b050": (["x goes from -240 to 240", "y goes from -180 to 180"], "Game Dev RU p.6 (lesson 2)"),
    "b061": (["add protection against a double hit: a pause after a hit (with blinking)",
              "one collision takes exactly one life"], "Game Dev RU p.13-14 (lesson 8)"),
    "b066": (["set the rotation style to «left-right»"], "Game Dev RU p.15-16 (lesson 10)"),
    "b073": (["three testers"], "Game Dev RU p.20 (lesson 14)"),
    "b086": (["what is needed", "about what", "how", "how much / how many"], "AI creativity RU p.6 (lesson 2)"),
    "b043": (["the final website has three pages"], "Web RU p.3 (overview), lesson 18"),
    "b122": (["groups of up to 8 students"], "every guide p.1 (overview)"),
    # lesson_ref
    "b115": (["four sounds for four events", "background music at 30% volume",
              "make at least one sound yourself (with AI or a microphone)"], "Game Dev RU p.15 (lesson 9)"),
    "b119": (["the same style phrase in all prompts makes pictures look like one book",
              "pixel art suits a platformer game", "changing the light changes the mood of the scene",
              "a style is chosen for the task, not only for beauty"], "AI creativity RU p.8 (lesson 4)"),
}


def main() -> None:
    here = Path(__file__).parent
    bench = {json.loads(x)["id"]: json.loads(x) for x in (here / "benchmark.jsonl").read_text(encoding="utf-8").splitlines() if x}
    lines = []
    for qid, (facts, source) in ANSWERS.items():
        q = bench[qid]
        assert q["split"] == "test" and q["answerable"], qid
        lines.append(json.dumps({"id": qid, "type": q["type"], "lang": q["lang"], "question": q["question"],
                                 "key_facts": facts, "source": source}, ensure_ascii=False))
    (here / "answer_set.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    counts: dict[str, int] = {}
    for qid in ANSWERS:
        counts[bench[qid]["type"]] = counts.get(bench[qid]["type"], 0) + 1
    print(f"{len(lines)} questions -> answer_set.jsonl; by type: {counts}")


if __name__ == "__main__":
    main()
