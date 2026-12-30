#pragma once
#include <string>
#include <string_view>
#include <vector>

// JSON 문자열 조각을 만드는 클래스.
class JsonWriter
{
public:
    // 따옴표와 escape를 포함한 JSON 문자열을 out 뒤에 붙인다.
    void appendString(std::string& out, std::string_view text) const;

    void appendStringArray(std::string& out, const std::vector<std::string>& items) const;
};
