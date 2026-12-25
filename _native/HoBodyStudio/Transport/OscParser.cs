using System;
using System.Buffers.Binary;
using System.Collections.Generic;
using System.Text;

namespace HoBody.Studio.Transport;

public readonly struct OscMessage
{
    public readonly string Address;
    public readonly object[] Arguments;

    public OscMessage(string address, object[] arguments)
    {
        Address = address;
        Arguments = arguments;
    }
}

/// <summary>
/// Dependency-free OSC 1.0 binary packet parser supporting single messages and nested #bundle packets.
/// Used for VMC Protocol (protocol.vmc.info) over UDP.
/// </summary>
public static class OscParser
{
    public static void ParsePacket(ReadOnlySpan<byte> data, List<OscMessage> output, int depth = 0)
    {
        if (data.Length < 4 || depth > 8) return;
        if (IsBundle(data))
        {
            // "#bundle\0" (8 bytes) + timetag (8 bytes) = 16 bytes header
            int offset = 16;
            while (offset + 4 <= data.Length)
            {
                int elemLen = BinaryPrimitives.ReadInt32BigEndian(data.Slice(offset, 4));
                offset += 4;
                if (elemLen <= 0 || offset + elemLen > data.Length) break;
                ParsePacket(data.Slice(offset, elemLen), output, depth + 1);
                offset += elemLen;
            }
            return;
        }

        if (TryParseMessage(data, out OscMessage msg))
            output.Add(msg);
    }

    private static bool IsBundle(ReadOnlySpan<byte> data)
    {
        if (data.Length < 16) return false;
        return data[0] == (byte)'#' && data[1] == (byte)'b' && data[2] == (byte)'u' &&
               data[3] == (byte)'n' && data[4] == (byte)'d' && data[5] == (byte)'l' &&
               data[6] == (byte)'e' && data[7] == 0;
    }

    private static bool TryParseMessage(ReadOnlySpan<byte> data, out OscMessage message)
    {
        message = default;
        int offset = 0;
        if (!TryReadPaddedString(data, ref offset, out string address) || !address.StartsWith('/'))
            return false;
        if (!TryReadPaddedString(data, ref offset, out string typeTags) || !typeTags.StartsWith(','))
            return false;

        int argCount = typeTags.Length - 1;
        var args = new object[argCount];
        for (int i = 0; i < argCount; i++)
        {
            char tag = typeTags[i + 1];
            switch (tag)
            {
                case 's':
                case 'S':
                    if (!TryReadPaddedString(data, ref offset, out string s)) return false;
                    args[i] = s;
                    break;
                case 'f':
                    if (offset + 4 > data.Length) return false;
                    args[i] = BinaryPrimitives.ReadSingleBigEndian(data.Slice(offset, 4));
                    offset += 4;
                    break;
                case 'd':
                    if (offset + 8 > data.Length) return false;
                    args[i] = BinaryPrimitives.ReadDoubleBigEndian(data.Slice(offset, 8));
                    offset += 8;
                    break;
                case 'i':
                    if (offset + 4 > data.Length) return false;
                    args[i] = BinaryPrimitives.ReadInt32BigEndian(data.Slice(offset, 4));
                    offset += 4;
                    break;
                case 'h':
                    if (offset + 8 > data.Length) return false;
                    args[i] = BinaryPrimitives.ReadInt64BigEndian(data.Slice(offset, 8));
                    offset += 8;
                    break;
                case 'b':
                    if (offset + 4 > data.Length) return false;
                    int blobLen = BinaryPrimitives.ReadInt32BigEndian(data.Slice(offset, 4));
                    offset += 4;
                    if (blobLen < 0 || offset + blobLen > data.Length) return false;
                    args[i] = data.Slice(offset, blobLen).ToArray();
                    offset += Align4(blobLen);
                    break;
                case 'T':
                    args[i] = true;
                    break;
                case 'F':
                    args[i] = false;
                    break;
                case 'N':
                case 'I':
                    args[i] = 0;
                    break;
                default:
                    return false;
            }
        }
        message = new OscMessage(address, args);
        return true;
    }

    private static bool TryReadPaddedString(ReadOnlySpan<byte> data, ref int offset, out string value)
    {
        value = string.Empty;
        if (offset >= data.Length) return false;
        int nul = data[offset..].IndexOf((byte)0);
        if (nul < 0) return false;
        value = Encoding.UTF8.GetString(data.Slice(offset, nul));
        offset += Align4(nul + 1);
        return offset <= data.Length;
    }

    private static int Align4(int n) => (n + 3) & ~3;

    /// <summary>Helper to encode a single OSC message (used by unit self-tests).</summary>
    public static byte[] EncodeMessage(string address, params object[] args)
    {
        var buf = new List<byte>(128);
        WritePaddedString(buf, address);
        var tags = new StringBuilder(",");
        foreach (object arg in args)
        {
            tags.Append(arg switch
            {
                string => 's',
                float => 'f',
                int => 'i',
                _ => throw new NotSupportedException("Unsupported OSC test arg type"),
            });
        }
        WritePaddedString(buf, tags.ToString());
        Span<byte> tmp = stackalloc byte[4];
        foreach (object arg in args)
        {
            switch (arg)
            {
                case string s:
                    WritePaddedString(buf, s);
                    break;
                case float f:
                    BinaryPrimitives.WriteSingleBigEndian(tmp, f);
                    buf.AddRange(tmp);
                    break;
                case int n:
                    BinaryPrimitives.WriteInt32BigEndian(tmp, n);
                    buf.AddRange(tmp);
                    break;
            }
        }
        return buf.ToArray();
    }

    private static void WritePaddedString(List<byte> buf, string text)
    {
        byte[] bytes = Encoding.UTF8.GetBytes(text);
        buf.AddRange(bytes);
        buf.Add(0);
        while (buf.Count % 4 != 0) buf.Add(0);
    }
}
