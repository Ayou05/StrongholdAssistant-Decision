using System.Drawing;
using ASPAssistant.Core.Services;

using var input = new BinaryReader(Console.OpenStandardInput());
while (true)
{
    int width = input.ReadInt32();
    if (width == 0) break;
    int height = input.ReadInt32();
    byte[] rgb = input.ReadBytes(checked(3 * width * height));
    Color Pixel(int x, int y)
    {
        int i = 3 * (y * width + x);
        return Color.FromArgb(rgb[i], rgb[i + 1], rgb[i + 2]);
    }
    Console.WriteLine(ScanHudPixels.CombatRound(width, height, Pixel, out _) != null);
}
