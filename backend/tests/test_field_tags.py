"""領域分類對照表（#134）：AI 抽取的英文領域換成固定的中文分類。例子都是資料裡真的出現過的寫法。"""

import pytest

from app.features.scholarships.field_tags import tags_for


@pytest.mark.parametrize("writing", ["artificial intelligence", "AI", "Machine Learning", "Computer Vision"])
def test_ai_writings_share_one_tag(writing: str) -> None:
    assert tags_for([writing]) == ["人工智慧"]


def test_ai_inside_another_word_is_not_ai() -> None:
    # 「ai」在 sustainable、Dairy 裡面，但不是整個字
    assert "人工智慧" not in tags_for(["sustainable development", "Sustainability"])


def test_one_writing_can_have_several_tags_without_repeats() -> None:
    assert tags_for(["Artificial Intelligence with Business Strategy", "AI"]) == ["人工智慧", "商管"]


def test_no_fields_means_no_tags() -> None:
    assert tags_for([]) == []


# 每一類一列：分類、應該對到的寫法、不應該對到的寫法（看起來像，其實是別的領域）
EXAMPLES = [
    ("人工智慧", ["Deep Learning", "Autonomous Robotics", "Executive MBA (AI)"], ["sustainable energies"]),
    ("資訊工程", ["Computer Science", "Computing & IT", "Cyber Security", "ICT"], ["Computer Vision", "Human Resource Management"]),
    ("資料科學與分析", ["Data Science", "Business Analytics", "Astrostatistics and Big Data"], ["IP & Data Law"]),
    ("商管", ["Business & Management", "MBA", "HRM", "Purchasing and Logistics Engineering"],
     ["waste management", "Natural Resources Management", "Public Administration"]),
    ("財金與會計", ["Finance", "Accounting"], ["Economics"]),
    ("經濟", ["Quantitative Economics", "global economy"], ["Circular Economy", "Bioeconomy"]),
    ("法律", ["Law", "Legal Practice", "Human Rights", "LLM"], ["Lexicography", "Criminology"]),
    ("電機電子", ["Electronical Engineering", "Microelectronics", "Photonics", "automatic control", "Smart Grids"],
     ["vector control"]),
    ("機械與航太", ["Mechanical Engineering", "Aerospace Engineering", "Naval Architecture", "Smart Manufacturing"],
     ["Space Science"]),
    ("土木建築", ["Civil Engineering", "Architecture", "Urban Planning", "building engineering"],
     ["Naval Architecture", "Urban and Environmental Sociology"]),
    ("化學與化工", ["Chemistry", "Petrochemical Engineering", "physical-chemistry", "Catalysis"], ["Biochemistry"]),
    ("材料", ["Material Science", "Nanotechnology", "Polymers Engineering", "metallurgical engineering"],
     ["medium and material-based art", "raw materials"]),
    ("物理與天文", ["Astrophysics", "nuclear fusion", "Quantum Technologies", "Nuclear Physics"], ["physical geography", "Physical Activity"]),
    ("數學", ["Applied Mathematics", "Mathematical Modelling"], ["STEM (Science, Technology, Engineering and Mathematics)"]),
    ("生命科學與生技", ["Biotechnology", "biosciences", "neuroscience", "Genomics"], ["Sustainable Cropping Systems"]),
    ("醫藥與公衛", ["Public Health", "Medicine", "pharmacy", "Nursing", "vaccinology"], ["Plant Health"]),
    ("環境永續與能源", ["environmental science", "Sustainability", "Renewable Energy", "climate crisis", "marine sciences"],
     ["virtual environments", "Heritage Conservation"]),
    ("農林食品", ["Agriculture", "Food Science", "forestry", "Plant Health"], ["cultural studies"]),
    ("社會科學", ["Political Science", "International Relations", "Psychology", "Sustainable Development"],
     ["urban development", "Emergency Care Systems Development and Leadership"]),
    ("人文與藝術", ["History", "Linguistics", "fine arts", "Philosophy", "Graphic Design"],
     ["Artificial Intelligence", "Advanced Design of Sustainable Ships and Offshore Structures", "Aquaculture"]),
    ("教育", ["Higher Education", "inclusive pedagogy"], ["Machine Learning"]),
    ("傳播媒體", ["Journalism", "Communication Studies", "Media"], ["Information and Communication Technology", "communications engineering"]),
    ("工程（綜合）", ["Engineering", "Technology", "STEM", "Mechanical Engineering"], ["Information Technology", "Food Technology"]),
]


@pytest.mark.parametrize(("tag", "writings", "others"), EXAMPLES, ids=[tag for tag, _, _ in EXAMPLES])
def test_each_tag_takes_its_writings_and_not_lookalikes(tag: str, writings: list[str], others: list[str]) -> None:
    assert [w for w in writings if tag not in tags_for([w])] == []  # 應該對到卻沒對到的
    assert [w for w in others if tag in tags_for([w])] == []  # 不應該對到卻對到的


def test_writings_too_broad_for_any_tag_get_none() -> None:
    # 太籠統、看過之後決定不分類的寫法，不會被硬塞進某一類
    assert tags_for(["Research", "Science"]) == []
