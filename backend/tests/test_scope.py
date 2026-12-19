"""判斷「綁在哪」的規則（issue #108，docs/scholarship-scope-plan.md「規則：判斷綁在哪」）。

例子都取自本機資料（2026-12-19），# 後面是卡片編號。
"""

from app.features.scholarships.scope import Card, judge, school_domain


def card(name: str, provider: str | None, *, main: bool = False, programme_site: bool = False,
         official_kind: bool = False, main_provider: str | None = None) -> Card:
    return Card(name=name, provider=provider, main=main, programme_site=programme_site,
                official_kind=official_kind, main_provider=main_provider)


def test_programme_site_main_and_own_awards_are_tied_to_the_programme() -> None:
    # 規則 1：學程網站的主角（#17 MITRA）
    assert judge(card("MITRA scholarship", "Université de Lille", main=True, programme_site=True)) == ("programme", False)
    # 規則 2：名稱含 Erasmus，就算提供者是某所大學（#5405）
    assert judge(card("Erasmus+ scholarship for studies (Madrid semester)", "PPKE",
                      programme_site=True, main_provider="IPCVAI Consortium")) == ("programme", False)
    # 規則 5：學程自己的其他獎學金（#2512）
    assert judge(card("PlantHealth Consortium scholarships", "PlantHealth Consortium",
                      programme_site=True, main_provider="PlantHealth Consortium")) == ("programme", False)


def test_external_funder_on_programme_site_is_a_portable_lead() -> None:
    # 規則 3：學程網站介紹的政府、基金會獎學金（#2483 Eiffel、#6150、#2413 INFN）
    assert judge(card("Eiffel Scholarships", "French Ministry of Foreign Affairs and International Development",
                      programme_site=True, main_provider="Université Jean Monnet (UJM)")) == ("portable", True)
    assert judge(card("Ramón Areces Foundation Grant", "Ramón Areces Foundation",
                      programme_site=True, main_provider="University of Santiago de Compostela")) == ("portable", True)
    assert judge(card("INFN scholarship", "INFN", programme_site=True,
                      main_provider="Universidad de Sevilla")) == ("portable", True)


def test_other_university_on_programme_site_is_a_school_lead() -> None:
    # 規則 4：學程網站提到的某校獎學金，真正官網是那所學校（#5680）
    assert judge(card("Quantum Scholarships for UGA Grenoble students", "University Grenoble Alpes",
                      programme_site=True, main_provider="EMM-Nano Consortium")) == ("school", True)
    # 邊界：提供者就是主角的學校（#6149）、或主角提供者是合辦名單的一部分（#6395）→ 仍是學程自己的
    assert judge(card("Scholarship from the University of Santiago de Compostela", "University of Santiago de Compostela",
                      programme_site=True, main_provider="University of Santiago de Compostela")) == ("programme", False)
    assert judge(card("MAIA Consortium Grants", "University of Girona, University of Bourgogne Europe",
                      programme_site=True, main_provider="University of Girona")) == ("programme", False)


def test_government_or_institution_site_is_the_portable_official_card() -> None:
    # 規則 6：政府、機構自己的網站（#2 Chevening、#414 Eiffel）
    assert judge(card("Chevening Scholarship", "UK Government", main=True, official_kind=True)) == ("portable", False)
    assert judge(card("France Excellence Eiffel scholarship program", "French Ministry for Europe and Foreign Affairs",
                      main=True, official_kind=True)) == ("portable", False)
    # 矛盾：機構和大學合辦（#312）→ 不確定
    assert judge(card("DAAD Zuse School of Embedded Composite AI", "DAAD / Technische Universität Dresden",
                      main=True, official_kind=True)) == ("unclear", False)


def test_external_funder_on_school_site_is_a_portable_lead() -> None:
    # 規則 7：學校網頁介紹的外部獎學金（#5636 Aziz、#4806 公司）；主角卡也一樣（#3898 Northumbria 頁的 Chevening）
    assert judge(card("Aziz Foundation scholarships", "Aziz Foundation",
                      main_provider="University of Exeter")) == ("portable", True)
    assert judge(card("Geekess Scholarship", "Geeks Ltd", main_provider="London School of Innovation")) == ("portable", True)
    assert judge(card("Chevening Scholarships", "Foreign and Commonwealth Office (FCO) and partner organisations",
                      main=True)) == ("portable", True)


def test_school_own_award_is_tied_to_the_school() -> None:
    # 規則 9：學校自己的獎學金（#5492 Bath）；同頁其他獎學金也一樣（#5493）
    assert judge(card("Bath Global Excellence Scholarship", "University of Bath", main=True)) == ("school", False)
    assert judge(card("Bath Merit Scholarships", "University of Bath", main_provider="University of Bath")) == ("school", False)


def test_external_name_with_school_provider_is_unclear() -> None:
    # 規則 8：名稱是外部單位、提供者卻寫學校，兩者矛盾（#6036 Aziz、#6389 Chevening、#5670 主角卡 COLFUTURO）
    assert judge(card("Aziz Foundation Scholarship (2027)", "University of Sussex",
                      main_provider="University of Sussex")) == ("unclear", False)
    assert judge(card("Chevening Partnership Scholarships", "Loughborough University",
                      main_provider="Loughborough University")) == ("unclear", False)
    assert judge(card("COLFUTURO Scholarship Loan programme", "University of York", main=True)) == ("unclear", False)


def test_school_domain_groups_subdomains() -> None:
    # 子網域併成同一所學校；兩段尾碼（.ac.uk）保留三段
    assert school_domain("https://education.ki.se/scholarships") == "ki.se"
    assert school_domain("https://www.bath.ac.uk/campaigns/") == "bath.ac.uk"
    # 邊界：aau.dk 與 au.dk 是不同學校，不能被併
    assert school_domain("https://www.en.aau.dk/") == "aau.dk"
    assert school_domain("https://masters.au.dk/") == "au.dk"
