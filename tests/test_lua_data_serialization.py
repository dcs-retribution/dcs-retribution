from game.missiongenerator.luagenerator import LuaData


def test_lua_data_serializes_values_alongside_child_objects() -> None:
    root = LuaData("root")
    root.add_key_value("uuid", "site-id")
    root.add_key_value("x", "1000")
    children = root.add_item("units")
    children.add_item().add_key_value("name", "AAA")

    serialized = root.serialize()

    assert serialized == (
        "root = {\n"
        '\tuuid = "site-id",\n'
        '\tx = "1000",\n'
        "\tunits = {\n"
        '\t\t{name = "AAA"}\n'
        "\t}\n"
        "}"
    )


def test_lua_data_child_only_serialization_is_unchanged() -> None:
    root = LuaData("root")
    root.add_item("child").add_key_value("name", "value")

    assert root.serialize() == 'root = {\n\tchild = {name = "value"}\n}'
