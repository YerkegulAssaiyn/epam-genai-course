"""Builds data/eval/benchmark.jsonl: the Module 4 test set (written once, then frozen).

Every question has a ground-truth answer location: (track, lesson), lesson 0 = track overview.
Some questions have several correct places (e.g. the list of AI tools is printed in three guides,
and a track overview sometimes repeats a fact from a lesson: "final project = 3 pages").
The RU and KK versions of the same lesson both count as correct.

Question types = the "operational conditions" the benchmark reports separately:
  direct      - Russian, close to the wording of the guide
  paraphrase  - Russian, everyday words of a parent / student, few keywords from the guide
  typo        - Russian with typos, no punctuation, slang
  kk          - Kazakh with Kazakh letters
  kk_plain    - Kazakh typed without special letters (as many people type on phones)
  en          - English question, the guides are in Russian / Kazakh (cross-lingual)
  lesson_ref  - the question names the lesson number
  oos         - out of scope: the guides do not answer it (the system must refuse)

Split: every 4th question goes to "dev" (allowed for tuning), the rest is "test" (only for the
final numbers). Run:  python data/eval/build_benchmark.py
"""
import json
from pathlib import Path

W, G, A = "web", "gamedev", "ai-creativity"

# (expected places, lang, type, question)
QUESTIONS = [
    # ---------------- Web development ----------------
    ([(W, 0)], "ru", "paraphrase", "Со скольки лет можно записаться на веб-разработку?"),
    ([(W, 0)], "en", "en", "How many lessons out of 18 must be passed to get the web development certificate?"),
    ([(W, 1)], "ru", "typo", "че делаем на самом первом уроке по сайтам"),
    ([(W, 1)], "kk_plain", "kk_plain", "Веб багытында бiрiншi сабактын уй тапсырмасы кандай?"),
    ([(W, 2)], "ru", "paraphrase", "Как разбить текст на сайте на разделы, как в настоящей статье?"),
    ([(W, 2)], "en", "en", "How do I split my page into sections with subheadings?"),
    ([(W, 3)], "ru", "paraphrase", "Почему на моей странице вместо картинки пустой значок?"),
    ([(W, 3)], "kk", "kk", "Екі бетті сілтеме арқылы қалай байланыстырамын?"),
    ([(W, 4)], "ru", "direct", "Как подключить CSS и поменять цвет фона страницы?"),
    ([(W, 4)], "en", "en", "How can AI help me choose a color palette for my website?"),
    ([(W, 4)], "kk_plain", "kk_plain", "Google Fonts шрифтын сайтка калай косамын?"),
    ([(W, 5)], "ru", "direct", "Чем отличаются padding и margin?"),
    ([(W, 5)], "ru", "typo", "как сделать карточку с тенью и скруглеными углами"),
    ([(W, 5)], "kk", "kk", "Карточкаға көлеңке мен дөңгелек бұрыштарды қалай жасаймын?"),
    ([(W, 6)], "ru", "paraphrase", "Как выложить сайт, чтобы его могли открыть друзья?"),
    ([(W, 6)], "ru", "direct", "Какие частые ошибки бывают при публикации сайта?"),
    ([(W, 6), (W, 18), (W, 0)], "en", "en", "In which lesson do students choose the topic of their final website?"),
    ([(W, 7)], "ru", "direct", "Как сделать таблицу на сайте?"),
    ([(W, 7)], "en", "en", "What are header, main and footer used for on a page?"),
    ([(W, 7)], "kk_plain", "kk_plain", "Сайтта тiзiм калай жасаймын?"),
    ([(W, 8)], "ru", "paraphrase", "Как поставить логотип слева, а меню справа в шапке сайта?"),
    ([(W, 8)], "en", "en", "What do justify-content and align-items do?"),
    ([(W, 9)], "kk", "kk", "Сайт телефонда дұрыс көрінбейді, не істеу керек?"),
    ([(W, 9)], "ru", "typo", "сайт на телефоне вылазит за край экрана что делать"),
    ([(W, 9)], "en", "en", "Why do I need the meta viewport tag?"),
    ([(W, 10)], "ru", "paraphrase", "Как сделать, чтобы кнопка меняла цвет, когда на неё наводишь мышку?"),
    ([(W, 10)], "en", "en", "How do I make gallery cards lift up smoothly on hover?"),
    ([(W, 11)], "ru", "direct", "Сколько баллов нужно, чтобы зачли мини-проект сайт-визитку?"),
    ([(W, 11)], "en", "en", "What does the mentor write to parents after the two-page business card project?"),
    ([(W, 12)], "ru", "paraphrase", "Как сделать, чтобы при нажатии на кнопку менялся текст на странице?"),
    ([(W, 12)], "kk", "kk", "Консольдегі қызыл қатені түсіну үшін ЖИ-ден қалай сұраймын?"),
    ([(W, 12)], "en", "en", "What is addEventListener used for?"),
    ([(W, 13)], "ru", "direct", "Как сделать конвертер тенге в доллары на JavaScript?"),
    ([(W, 13)], "ru", "typo", "почему число из поля ввода складывается как строка"),
    ([(W, 14)], "ru", "paraphrase", "Как сделать на сайте игру, где компьютер загадывает число?"),
    ([(W, 14)], "kk_plain", "kk_plain", "JavaScript та егер-онда шартын калай жазамын?"),
    ([(W, 15)], "en", "en", "How do I show a random fact from a list when a button is clicked?"),
    ([(W, 15)], "ru", "direct", "Что делать, когда кнопка «Следующий» дошла до конца списка?"),
    ([(W, 16)], "ru", "paraphrase", "Как правильно спросить ИИ, почему мой код не работает?"),
    ([(W, 16)], "kk", "kk", "ЖИ ұсынған өзгерісті түсінбесем, оны кодқа қосу керек пе?"),
    ([(W, 17)], "ru", "direct", "Что написать в README финального проекта сайта?"),
    ([(W, 18)], "ru", "direct", "Сколько минут выступает ученик на защите сайта?"),
    ([(W, 18), (W, 6), (W, 0)], "en", "en", "How many pages must the final website have?"),
    ([(W, 0), (W, 18)], "kk", "kk", "Веб-әзірлеу бағытында сертификат алу үшін не керек?"),

    # ---------------- Game Dev (Scratch), guide only in Russian ----------------
    ([(G, 0)], "ru", "paraphrase", "С какого возраста ребёнку подходит Game Dev?"),
    ([(G, 0)], "en", "en", "Why does the game development track use Scratch instead of real code?"),
    ([(G, 1)], "ru", "typo", "какую игру делают на самом первом уроке скретча"),
    ([(G, 1)], "kk", "kk", "Scratch-та алғашқы ойынды қалай жасаймын?"),
    ([(G, 2)], "ru", "paraphrase", "Как сделать, чтобы персонаж не убегал за край экрана?"),
    ([(G, 2)], "en", "en", "What are the x and y limits of the Scratch stage?"),
    ([(G, 3)], "ru", "paraphrase", "Как нарисовать своего героя для игры с помощью нейросети?"),
    ([(G, 3)], "kk_plain", "kk_plain", "Ойынга оз кейипкеримди ЖИ мен калай жасаймын?"),
    ([(G, 4)], "ru", "direct", "Почему касание предмета не срабатывает без блока «всегда»?"),
    ([(G, 4)], "en", "en", "How do I make an item disappear when the player touches it?"),
    ([(G, 5)], "ru", "direct", "Как добавить в игру счёт и таймер?"),
    ([(G, 5)], "ru", "typo", "счет не обнуляется при новой игре продолжаеться со старого"),
    ([(G, 5)], "kk", "kk", "Ойында ұпайды қалай санаймын?"),
    ([(G, 6), (G, 0)], "en", "en", "When do students choose the world for their game?"),
    ([(G, 7)], "ru", "paraphrase", "Как сделать врага, который сам ходит туда-сюда?"),
    ([(G, 7)], "kk_plain", "kk_plain", "Скретчте жау калай жасаймын?"),
    ([(G, 8)], "en", "en", "How do I stop the player from losing all three lives at once?"),
    ([(G, 8), (G, 13)], "ru", "direct", "Как сделать экран «Игра окончена»?"),
    ([(G, 9)], "ru", "direct", "На какую громкость ставить фоновую музыку в игре?"),
    ([(G, 9)], "kk", "kk", "Ойынға дыбыстар қалай қосамын?"),
    ([(G, 10)], "ru", "paraphrase", "Как сделать, чтобы персонаж шевелился, когда идёт?"),
    ([(G, 10)], "en", "en", "Why does my sprite walk upside down when it turns left?"),
    ([(G, 11)], "ru", "direct", "Как перейти на второй уровень в Scratch?"),
    ([(G, 11)], "en", "en", "What are broadcast messages used for in Scratch?"),
    ([(G, 12)], "ru", "direct", "Сколько баллов нужно для зачёта мини-проекта игры на два уровня?"),
    ([(G, 13)], "ru", "paraphrase", "Как сделать в игре стартовое меню с кнопкой «Играть»?"),
    ([(G, 13)], "kk_plain", "kk_plain", "Ойынга бастапкы мазир калай жасаймын?"),
    ([(G, 14)], "ru", "paraphrase", "Как понять, не слишком ли сложная моя игра?"),
    ([(G, 14)], "en", "en", "How many testers should play my game for the balance homework?"),
    ([(G, 15)], "ru", "direct", "Как с помощью ИИ придумать новую механику для игры?"),
    ([(G, 15)], "en", "en", "How can AI help me come up with a name for my game?"),
    ([(G, 16)], "ru", "direct", "Что такое метод трёх вопросов при поиске багов?"),
    ([(G, 16)], "kk", "kk", "Ойындағы қатені қалай тауып, түзетемін?"),
    ([(G, 16)], "ru", "typo", "игра глючит как найти причину а не тыкать наугад"),
    ([(G, 17), (G, 18), (G, 0)], "ru", "direct", "Сколько уровней должно быть в финальной игре?"),
    ([(G, 18)], "en", "en", "How long does each student present at the game showcase?"),

    # ---------------- AI creativity ----------------
    ([(A, 0)], "ru", "paraphrase", "Для какого возраста трек AI-творчество?"),
    ([(A, 0)], "kk", "kk", "ЖИ шығармашылығы бағыты қанша сабақтан тұрады?"),
    ([(A, 0)], "en", "en", "Which track is the starting track of the school?"),
    ([(A, 1)], "en", "en", "Can I ask the AI to rewrite its story to make it funnier?"),
    ([(A, 1)], "ru", "paraphrase", "Что ребёнок делает на самом первом занятии с ИИ?"),
    ([(A, 2)], "en", "en", "What are the four parts of a good prompt?"),
    ([(A, 2)], "kk_plain", "kk_plain", "Жаксы сурау калай курастырылады?"),
    ([(A, 3)], "ru", "paraphrase", "Как описать картинку, чтобы ИИ нарисовал именно то, что я хочу?"),
    ([(A, 4)], "ru", "direct", "Как сделать несколько картинок в одном стиле, как из одной книжки?"),
    ([(A, 4)], "kk", "kk", "Бір стильдегі үш суретті қалай жасаймын?"),
    ([(A, 5)], "ru", "paraphrase", "Как придумать своего героя: имя, характер, внешность?"),
    ([(A, 5)], "en", "en", "What goes on a character card?"),
    ([(A, 6)], "kk", "kk", "Кейіпкерім әр суретте басқаша шығады, не істеймін?"),
    ([(A, 6)], "ru", "typo", "герой на каждой картинке выходит разный как сделать одинаковым"),
    ([(A, 7)], "ru", "direct", "Из каких пяти частей состоит история?"),
    ([(A, 7)], "en", "en", "Why does a story need a problem for the hero?"),
    ([(A, 8), (A, 0)], "ru", "direct", "Сколько кадров должно быть в комиксе?"),
    ([(A, 8)], "kk_plain", "kk_plain", "Комиксты калай жасаймыз?"),
    ([(A, 9)], "ru", "paraphrase", "Как подобрать голос для своего персонажа?"),
    ([(A, 9)], "en", "en", "Should a big bear and a small bird have different voices?"),
    ([(A, 10)], "ru", "direct", "Как подобрать музыку под настроение сцены?"),
    ([(A, 10)], "kk", "kk", "Әңгімеме музыканы қалай таңдаймын?"),
    ([(A, 11)], "ru", "paraphrase", "Как сделать из картинки короткое видео?"),
    ([(A, 11)], "en", "en", "How can I animate a still picture with AI?"),
    ([(A, 12), (W, 16), (G, 15)], "ru", "direct", "Какие бывают виды ИИ-инструментов?"),
    ([(A, 12), (A, 11)], "kk", "kk", "Видео жасау үшін қандай ЖИ құралын таңдаймын?"),
    ([(A, 13)], "en", "en", "How can I tell if a photo was made by AI?"),
    ([(A, 13)], "kk_plain", "kk_plain", "Суреттi ЖИ жасаганын калай билемин?"),
    ([(A, 13)], "ru", "typo", "как понять что фотка фейк"),
    ([(A, 14)], "ru", "paraphrase", "Может ли ИИ выдумывать факты и как это проверить?"),
    ([(A, 14)], "en", "en", "How do I check the facts that AI gave me?"),
    ([(A, 15)], "ru", "direct", "Как сделать афишу к своей истории?"),
    ([(A, 16)], "ru", "paraphrase", "Что происходит на показе работ в конце AI-творчества?"),
    ([(A, 15), (A, 16), (A, 0)], "en", "en", "How long does each child talk about their project at the final show?"),

    # ---------------- Lesson number given ----------------
    ([(G, 9)], "ru", "lesson_ref", "Что задают на дом в 9 уроке гейм дева?"),
    ([(W, 13)], "ru", "lesson_ref", "О чём 13-й урок веб-разработки?"),
    ([(A, 5)], "kk", "lesson_ref", "AI-шығармашылық 5-сабағында не істейміз?"),
    ([(W, 7)], "en", "lesson_ref", "What is the homework in lesson 7 of the web track?"),
    ([(A, 4)], "ru", "lesson_ref", "Какой тест в 4 уроке AI-творчества?"),
    ([(G, 2)], "en", "lesson_ref", "What do we build in Game Dev lesson 2?"),

    # ---------------- Across tracks ----------------
    ([(W, 0), (G, 0), (A, 0)], "ru", "paraphrase", "Обучение в Urpaq платное?"),
    ([(W, 0), (G, 0), (A, 0)], "en", "en", "How many students are in one group?"),

    # ---------------- Out of scope: must be refused ----------------
    ([], "ru", "oos", "Как установить Python на Windows?"),
    ([], "ru", "oos", "Как написать сайт на React с бэкендом на Django?"),
    ([], "en", "oos", "How do I make a 3D game in Unity?"),
    ([], "en", "oos", "What is the capital of Australia?"),
    ([], "kk", "oos", "Астанада қандай мұражайлар бар?"),
    ([], "kk_plain", "oos", "Ертен мектепте сабак бола ма?"),
    ([], "ru", "oos", "Посоветуй хороший ноутбук для ребёнка"),
    ([], "ru", "oos", "Кто выиграл последний чемпионат мира по футболу?"),
    ([], "en", "oos", "Write me a poem about cats"),
    ([], "kk", "oos", "Бешбармақты қалай пісіремін?"),
]


def main() -> None:
    out = Path(__file__).with_name("benchmark.jsonl")
    lines = []
    for i, (expected, lang, qtype, question) in enumerate(QUESTIONS, start=1):
        lang = "kk" if lang == "kk_plain" else lang
        lines.append(json.dumps({
            "id": f"b{i:03d}",
            "split": "dev" if i % 4 == 0 else "test",
            "lang": lang,
            "type": qtype,
            "question": question,
            "expected": [[t, lesson] for t, lesson in expected],
            "answerable": bool(expected),
        }, ensure_ascii=False))
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    rows = [json.loads(x) for x in lines]
    print(f"{len(rows)} questions -> {out}")
    for key in ("split", "type", "lang"):
        counts: dict[str, int] = {}
        for r in rows:
            counts[r[key]] = counts.get(r[key], 0) + 1
        print(f"  by {key}: {counts}")


if __name__ == "__main__":
    main()
