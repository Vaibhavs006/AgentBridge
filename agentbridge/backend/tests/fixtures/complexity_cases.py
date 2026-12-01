def straight():                      # 1
    return 1


def one_if(x):                       # 2
    if x:
        return 1
    return 0


def if_elif_else(x):                 # 3
    if x > 0:
        return 1
    elif x < 0:
        return -1
    else:
        return 0


def loops_and_bools(xs):             # 1 + for + while + if + (and,or chain of 3 -> 2) = 6
    for x in xs:
        while x:
            x -= 1
    if xs and len(xs) > 2 or xs is None:
        return True
    return False


def try_except(x):                   # 1 + 2 handlers = 3 (else/finally add nothing)
    try:
        return int(x)
    except ValueError:
        return 0
    except TypeError:
        return -1
    else:
        pass
    finally:
        pass


def comprehension_and_ternary(xs):   # 1 + comp for + comp if + ternary = 4
    ys = [x for x in xs if x]
    return ys if ys else None


def outer(x):                        # 2: nested def does not count toward outer
    def inner(y):                    # 3
        if y:
            return 1
        elif y is None:
            return 2
        return 3
    if x:
        return inner(x)
    return 0


def matcher(cmd):                    # 1 + 3 cases = 4
    match cmd:
        case "a":
            return 1
        case "b":
            return 2
        case _:
            return 3
