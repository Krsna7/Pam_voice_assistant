from datetime import date, datetime, time

import dates
import spoken

MON = datetime(2026, 3, 2, 10, 0)  # a Monday


def test_digits_and_phones():
    assert spoken.phone("+1 (415) 555-0134") == "four one five, five five five, zero one three four"
    assert spoken.digits("12345") == "one two three, four five"
    assert spoken.digits("") == ""


def test_dates_times_money_email_spell():
    assert spoken.say_date(date(2026, 3, 4), today=date(2026, 3, 2)) == "Wednesday, March 4th"
    assert spoken.say_date(date(2026, 3, 3), today=date(2026, 3, 2)).startswith("tomorrow")
    assert spoken.say_date(date(2027, 1, 1), today=date(2026, 3, 2)).endswith("2027")
    assert spoken.say_date(date(2026, 3, 22), today=date(2026, 3, 2)) == "Sunday, March 22nd"
    assert spoken.say_time(time(14)) == "2 in the afternoon" and spoken.say_time(time(9, 30)) == "9:30 in the morning"
    assert spoken.say_time(time(12)) == "noon"
    assert spoken.say_money("$1,250.50") == "one thousand two hundred fifty dollars and fifty cents"
    assert spoken.say_money("1") == "one dollar"
    assert spoken.say_email("Ann.Lee@x-y.com") == "ann dot lee at x dash y dot com"
    assert spoken.spell("Nimmala") == "N, I, M, M, A, L, A"


def test_options_are_two_or_three_at_a_time():
    assert spoken.options(["Tuesday at 2", "Wednesday at 10", "Thursday at 4", "Friday at 9"]).startswith(
        "Tuesday at 2, Wednesday at 10, or Thursday at 4. Which works best?")
    assert "1 more" in spoken.options(list("abcd")) and spoken.options([]) == ""
    assert spoken.options(["only"]) == "only. Which works best?"


def test_read_back_by_kind():
    assert spoken.read_back("email", "a@b.co") == "a at b dot co"
    assert spoken.read_back("date", "2026-03-04", today=date(2026, 3, 2)) == "Wednesday, March 4th"
    assert spoken.read_back("time", "14:30") == "2:30 in the afternoon"


def test_relative_dates():
    r = dates.resolve
    assert r("tomorrow morning", MON).day == date(2026, 3, 3) and r("tomorrow morning", MON).part == "morning"
    assert r("day after tomorrow", MON).day == date(2026, 3, 4)
    assert r("friday", MON).day == date(2026, 3, 6)
    assert r("monday", MON).day == date(2026, 3, 9)  # today is Monday: the next one
    assert r("this monday", MON).day == date(2026, 3, 2)
    nf = r("next friday", MON)
    assert nf.day == date(2026, 3, 13) and nf.ambiguous  # could mean the 6th: read it back
    assert r("a week from tuesday", MON).day == date(2026, 3, 10)
    assert r("two weeks from tuesday", MON).day == date(2026, 3, 17)
    assert r("in 3 days", MON).day == date(2026, 3, 5)
    assert r("in two weeks", MON).day == date(2026, 3, 16)
    assert r("the 15th", MON).day == date(2026, 3, 15)
    assert r("the 1st", MON).day == date(2026, 4, 1)
    assert r("march 20", MON).day == date(2026, 3, 20)
    assert r("january 5th", MON).day == date(2027, 1, 5)
    assert r("3/20", MON).day == date(2026, 3, 20)
    assert r("friday at 3 pm", MON).at == time(15)
    assert r("friday at 3", MON).at == time(15)  # office-hours reading; read it back
    assert r("tuesday afternoon", MON).part == "afternoon"
    assert r("tonight", MON).part == "evening"
    assert r("next week", MON) is None and r("whenever", MON) is None and r("", MON) is None
    assert r("february 30", MON) is None
    assert "Friday" in r("friday", MON).said
