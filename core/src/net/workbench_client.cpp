#include "net/workbench_client.hpp"

#include <winsock2.h>
#include <ws2tcpip.h>

#include <algorithm>
#include <array>
#include <stdexcept>

WorkbenchClient::WorkbenchClient(std::uint16_t workbenchPort)
    : port(workbenchPort)
{
    WSADATA data{};
    if (WSAStartup(MAKEWORD(2, 2), &data) != 0)
    {
        throw std::runtime_error("WSAStartup failed");
    }
}

WorkbenchClient::~WorkbenchClient()
{
    closeSocket();
    WSACleanup();
}

WorkbenchResponse WorkbenchClient::call(std::string_view jsonPayload)
{
    connectToWorkbench();

    std::string request;
    appendInteger(request, 1); // 프로토콜 버전
    appendString(request, "EnBL");
    appendString(request, "JsonRPC");
    appendString(request, jsonPayload);
    sendAll(request);

    WorkbenchResponse response;
    response.errorCode = receiveString();
    response.payload = receiveString();
    closeSocket();
    return response;
}

void WorkbenchClient::connectToWorkbench()
{
    closeSocket();
    const SOCKET handle = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (handle == INVALID_SOCKET)
    {
        throw std::runtime_error("cannot create socket");
    }
    socketHandle = handle;
    isOpen = true;

    // 에셋 import는 오래 걸릴 수 있어서 응답은 2분까지 기다린다.
    const DWORD timeout = 120000;
    setsockopt(handle, SOL_SOCKET, SO_RCVTIMEO, reinterpret_cast<const char*>(&timeout), sizeof(timeout));
    setsockopt(handle, SOL_SOCKET, SO_SNDTIMEO, reinterpret_cast<const char*>(&timeout), sizeof(timeout));

    sockaddr_in address{};
    address.sin_family = AF_INET;
    address.sin_port = htons(port);
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (connect(handle, reinterpret_cast<const sockaddr*>(&address), sizeof(address)) != 0)
    {
        throw std::runtime_error("cannot connect to Workbench at 127.0.0.1:" + std::to_string(port)
            + " (is it running with NET API enabled?)");
    }
}

void WorkbenchClient::closeSocket()
{
    if (isOpen)
    {
        closesocket(socketHandle);
        isOpen = false;
    }
}

void WorkbenchClient::sendAll(std::string_view data)
{
    while (!data.empty())
    {
        const std::size_t chunk = std::min<std::size_t>(data.size(), 1 << 20);
        const int sent = send(socketHandle, data.data(), static_cast<int>(chunk), 0);
        if (sent <= 0)
        {
            throw std::runtime_error("failed to send request to Workbench");
        }
        data.remove_prefix(static_cast<std::size_t>(sent));
    }
}

void WorkbenchClient::receiveExact(char* buffer, std::size_t size)
{
    std::size_t received = 0;
    while (received < size)
    {
        const std::size_t chunk = std::min<std::size_t>(size - received, 1 << 20);
        const int count = recv(socketHandle, buffer + received, static_cast<int>(chunk), 0);
        if (count == 0)
        {
            throw std::runtime_error("Workbench closed the connection before the response ended");
        }
        if (count < 0)
        {
            throw std::runtime_error("failed to receive response from Workbench (error "
                + std::to_string(WSAGetLastError()) + ")");
        }
        received += static_cast<std::size_t>(count);
    }
}

std::string WorkbenchClient::receiveString()
{
    const std::uint32_t maxLength = 64u * 1024u * 1024u;
    std::array<char, 4> header{};
    receiveExact(header.data(), header.size());

    std::uint32_t length = 0;
    for (std::size_t i = 0; i < header.size(); ++i)
    {
        length |= static_cast<std::uint32_t>(static_cast<unsigned char>(header[i])) << (8 * i);
    }
    if (length > maxLength)
    {
        throw std::runtime_error("invalid response length from Workbench");
    }

    std::string text(length, '\0');
    receiveExact(text.data(), text.size());
    return text;
}

void WorkbenchClient::appendInteger(std::string& out, std::uint32_t value) const
{
    for (int shift = 0; shift < 32; shift += 8)
    {
        out += static_cast<char>((value >> shift) & 0xFF);
    }
}

void WorkbenchClient::appendString(std::string& out, std::string_view text) const
{
    appendInteger(out, static_cast<std::uint32_t>(text.size()));
    out += text;
}
