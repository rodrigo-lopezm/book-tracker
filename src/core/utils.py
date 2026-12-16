_ISBN_DASH_TRANSLATION = str.maketrans("", "", "-\u2010\u2011\u2012\u2013\u2014\u2015\u2212")


def clean_isbn(raw_isbn: str) -> str:
    return "".join(raw_isbn.split()).translate(_ISBN_DASH_TRANSLATION).upper()


def _validate_isbn10(isbn: str) -> bool:
    if isbn[0:9].isascii() and isbn[0:9].isdigit():
        checksum10 = 0
        for i in range(9):
            checksum10 += int(isbn[i]) * (10 - i)
        if isbn[9].upper() == "X":
            checksum10 += 10
        elif isbn[9].isascii() and isbn[9].isdigit():
            checksum10 += int(isbn[9])
        else:
            return False

        if checksum10 % 11 == 0:
            return True
    return False


def _validate_isbn13(isbn: str) -> bool:
    checksum13 = 0
    if isbn.isascii() and isbn.isdigit() and isbn.startswith(("978", "979")):
        for i in range(13):
            if i % 2 == 0:
                checksum13 += int(isbn[i]) * 1
            else:
                checksum13 += int(isbn[i]) * 3
        if checksum13 % 10 == 0:
            return True
    return False


def validate_isbn(isbn: str) -> bool:
    if not isinstance(isbn, str):
        return False
    isbn = clean_isbn(isbn)
    if len(isbn) == 10:
        return _validate_isbn10(isbn)
    elif len(isbn) == 13:
        return _validate_isbn13(isbn)
    return False


def to_isbn13(raw_isbn: str) -> str:
    if not isinstance(raw_isbn, str):
        raise ValueError("ISBN must be a string.")

    isbn = clean_isbn(raw_isbn)
    if not validate_isbn(isbn):
        raise ValueError(f"Invalid ISBN: {raw_isbn!r}.")
    if len(isbn) == 13:
        return isbn

    isbn13_prefix = f"978{isbn[:9]}"
    weighted_sum = sum(
        int(digit) * (1 if index % 2 == 0 else 3) for index, digit in enumerate(isbn13_prefix)
    )
    check_digit = (10 - weighted_sum % 10) % 10
    return f"{isbn13_prefix}{check_digit}"
