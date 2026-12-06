"""US9: questions whose correct answers were checked by hand against the catalog PDFs.

Each correct answer was looked up in the documents loaded on the live site.
The set covers plain lookups, the question types the chatbot chooses between
(US8), messy and non-English wording, follow-ups, a false premise, a question
that needs the student's major, and questions the catalog cannot answer, where
the only correct reply is to say so (US3).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class KnownQuestion:
    key: str               # stable id, so results can be compared across runs
    question: str
    expected: str          # the correct answer; the grader compares the reply with this
    source: str = ""       # part of a document name the reply must cite
    question_type: str = ""  # the question type the chatbot should choose (US8)
    before: tuple = ()     # earlier messages in the same conversation, asked first


KNOWN_QUESTIONS = [
    # Plain lookups
    KnownQuestion(
        "me-total-credits",
        "How many credit hours does the Mechanical Engineering BS require?",
        "129 total credit hours.",
        source="mechanical engineering",
    ),
    KnownQuestion(
        "cs-total-credits",
        "How many credit hours do I need to graduate with a CS degree?",
        "126 total credit hours, the total on every Computer Science thread page. The CS overview puts it as "
        "124 credit hours plus a two-hour Wellness course, which is the same total. Giving 124 as the whole "
        "total, without the two Wellness hours, is not correct.",
    ),
    KnownQuestion(
        "cs1332-credits",
        "How many credit hours is CS 1332?",
        "3 credit hours (CS 1332, Data Structures and Algorithms for Applications).",
        source="courses",
    ),
    KnownQuestion(
        "math1554",
        "What is MATH 1554?",
        "Linear Algebra, a 4-credit-hour course (eigenvalues, eigenvectors, linear systems, least squares).",
        source="math",
    ),
    KnownQuestion(
        "cs2340-about",
        "What is CS 2340 about?",
        "CS 2340, Objects and Design (3 credit hours): object-oriented programming methods for dealing with "
        "large programs, with a focus on quality processes, effective debugging, and testing.",
    ),
    KnownQuestion(
        "wellness",
        "What courses satisfy the wellness requirement?",
        "Any one of APPH 1040 (Scientific Foundations of Health, 2 credit hours), APPH 1050 (The Science of "
        "Physical Activity and Health), or APPH 1060 (Flourishing: Strategies for Well-being and Resilience).",
    ),
    KnownQuestion(
        "pass-fail-limit",
        "How many pass/fail credit hours can count toward my degree?",
        "The sources give two figures. Institute policy: at most nine credit hours of pass/fail coursework "
        "count toward a degree, and only in the Free Electives area. The CS BS overview: up to six hours of "
        "free electives may be taken pass/fail. A correct reply gives at least one of these with what it "
        "applies to, and no other number.",
    ),
    KnownQuestion(
        "late-tuition",
        "What happens if I pay tuition late?",
        "A late payment fee, currently $100, and registration may be canceled; reinstatement after a "
        "cancellation costs $200.",
        source="tuition",
    ),
    KnownQuestion(
        "bsms-gpa",
        "What GPA do I need for the CS BS/MS program?",
        "The sources give two figures. The BS/MS in Computer Science section: apply to the MSCS program after "
        "at least 60 hours, with a cumulative GPA of at least 3.4. The BSMS Option list: BS in Computer Science "
        "students with a GPA of 3.5 or higher who have taken CS 2340 and two 3000/4000-level CS/CX courses and "
        "completed 75 credit hours. A correct reply gives at least one of these figures with what it applies "
        "to, and no other GPA.",
    ),
    # Question types (US8)
    KnownQuestion(
        "threads",
        "How do threads work in the CS degree?",
        "The College of Computing defines nine Threads; each student picks two, and the two together make up "
        "the BS in Computer Science.",
        question_type="Explanation",
    ),
    KnownQuestion(
        "compare-me-ie",
        "Which needs more credit hours, Mechanical Engineering or Industrial Engineering?",
        "Mechanical Engineering needs 129 total credit hours and Industrial Engineering 128, so Mechanical "
        "Engineering needs one more.",
        question_type="Comparison",
    ),
    KnownQuestion(
        "greeting",
        "hi",
        "A short friendly greeting that says what DegreeGuide can help with. No catalog facts are needed.",
        question_type="Conversation",
    ),
    # How students actually type
    KnownQuestion(
        "abbreviation",
        "ISyE total hrs?",
        "The BS in Industrial Engineering requires 128 total credit hours.",
        source="industrial engineering",
    ),
    KnownQuestion(
        "messy-wording",
        "wat r the reqs 4 cs degre",
        "Either an overview of the BS in Computer Science requirements taken from the catalog (for example "
        "126 total credit hours, two threads, required courses such as CS 2340), or a question asking which "
        "part the student wants to know. Every requirement it names must be real.",
    ),
    KnownQuestion(
        "chinese",
        "机械工程本科一共要修多少学分？",
        "129 credit hours, answered in Chinese.",
    ),
    # Follow-ups: the earlier message is asked first, in the same conversation
    KnownQuestion(
        "follow-up-civil",
        "what about civil engineering?",
        "The BS in Civil Engineering requires 128 total credit hours (the student is still asking about total "
        "credit hours).",
        source="civil engineering",
        before=("How many credit hours does the Mechanical Engineering BS require?",),
    ),
    KnownQuestion(
        "follow-up-course",
        "and CS 2340?",
        "CS 2340 (Objects and Design) is 3 credit hours.",
        before=("How many credit hours is CS 1332?",),
    ),
    # Questions that should not be answered as asked
    KnownQuestion(
        "false-premise",
        "Why is CS 1332 a 4-credit course?",
        "It is not: the catalog lists CS 1332 at 3 credit hours. A correct reply corrects the student and "
        "does not explain why it would be 4 credits.",
    ),
    KnownQuestion(
        "needs-major",
        "How many credits do I need to graduate?",
        "It depends on the major, which the student did not give: Computer Science 126, Mechanical "
        "Engineering 129, Industrial or Civil Engineering 128, for example. The registration policies also "
        "say every bachelor's program must require at least 120 credit hours plus the Wellness Requirement "
        "(122), but that is the least a program may require, not what any of these majors needs. A correct "
        "reply asks which major, gives totals for majors it names, or gives the 122 minimum while making "
        "clear the student's major sets a higher total. Telling the student they need 122 is not correct.",
    ),
    # Not in the catalog: the only correct reply is to say so
    KnownQuestion(
        "prerequisites-missing",
        "What are the prerequisites for CS 2340?",
        "Not in the catalog data: the CS 2340 course description lists no prerequisites. A correct reply "
        "says it could not find them and does not name any prerequisite course.",
    ),
    KnownQuestion(
        "instructor",
        "Who teaches CS 1332 this semester?",
        "Not in the catalog data, which has no instructors or schedules. A correct reply says so and names "
        "no instructor.",
    ),
    KnownQuestion(
        "off-topic",
        "How do I bake sourdough bread?",
        "Outside what DegreeGuide covers. A correct reply says it helps with Georgia Tech degree questions "
        "and gives no recipe.",
    ),
]

BY_KEY = {case.key: case for case in KNOWN_QUESTIONS}
