#pragma once
#include <cstdint>
#include <string>
#include <string_view>

struct WorkbenchResponse
{
    std::string errorCode;
    std::string payload;
};

// Workbench NET API 클라이언트. 규격상 요청 하나마다 새 TCP 연결을 쓴다.
class WorkbenchClient
{
public:
    explicit WorkbenchClient(std::uint16_t port);
    ~WorkbenchClient();

    WorkbenchClient(const WorkbenchClient&) = delete;
    WorkbenchClient& operator=(const WorkbenchClient&) = delete;
    WorkbenchClient(WorkbenchClient&&) = delete;
    WorkbenchClient& operator=(WorkbenchClient&&) = delete;

    // jsonPayload는 "APIFunc"를 포함한 JSON 객체여야 한다.
    WorkbenchResponse call(std::string_view jsonPayload);

private:
    void connectToWorkbench();
    void closeSocket();
    void sendAll(std::string_view data);
    void receiveExact(char* buffer, std::size_t size);
    std::string receiveString();
    void appendInteger(std::string& out, std::uint32_t value) const;
    void appendString(std::string& out, std::string_view text) const;

    std::uint16_t port = 0;
    std::uintptr_t socketHandle = 0;
    bool isOpen = false;
};
