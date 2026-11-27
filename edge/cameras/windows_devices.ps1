# Pouze seznam DirectShow zařízení; kamery se neotevírají ani nepřekonfigurují.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;

[ComImport, Guid("29840822-5B84-11D0-BD3B-00A0C911CE86"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface ICameraEnumerator {
    [PreserveSig] int CreateClassEnumerator(ref Guid category, out IEnumMoniker devices, int flags);
}
[ComImport, Guid("55272A00-42CB-11CE-8135-00AA004BB851"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface ICameraProperties {
    [PreserveSig] int Read([MarshalAs(UnmanagedType.LPWStr)] string name, [In, Out, MarshalAs(UnmanagedType.Struct)] ref object value, IntPtr log);
    [PreserveSig] int Write([MarshalAs(UnmanagedType.LPWStr)] string name, [In, MarshalAs(UnmanagedType.Struct)] ref object value);
}
public class CameraDevice {
    public int index;
    public string name;
    public string device_path;
}
public static class CameraInventory {
    static string Read(ICameraProperties properties, string name) {
        object value = null;
        return properties.Read(name, ref value, IntPtr.Zero) == 0 ? Convert.ToString(value) : "";
    }
    public static CameraDevice[] Enumerate() {
        var result = new List<CameraDevice>();
        var enumerator = (ICameraEnumerator)Activator.CreateInstance(Type.GetTypeFromCLSID(new Guid("62BE5D10-60EB-11D0-BD3B-00A0C911CE86")));
        IEnumMoniker devices = null;
        try {
            var category = new Guid("860BB310-5D01-11D0-BD3B-00A0C911CE86");
            int status = enumerator.CreateClassEnumerator(ref category, out devices, 0);
            if (status < 0) Marshal.ThrowExceptionForHR(status);
            if (status != 0) return result.ToArray();
            var entry = new IMoniker[1];
            int index = 0;
            while (devices.Next(1, entry, IntPtr.Zero) == 0) {
                object storage = null;
                try {
                    var iid = typeof(ICameraProperties).GUID;
                    entry[0].BindToStorage(null, null, ref iid, out storage);
                    var properties = (ICameraProperties)storage;
                    result.Add(new CameraDevice { index = index, name = Read(properties, "FriendlyName"), device_path = Read(properties, "DevicePath") });
                } finally {
                    if (storage != null) Marshal.ReleaseComObject(storage);
                    Marshal.ReleaseComObject(entry[0]);
                }
                index++;
            }
            return result.ToArray();
        } finally {
            if (devices != null) Marshal.ReleaseComObject(devices);
            Marshal.ReleaseComObject(enumerator);
        }
    }
}
'@
ConvertTo-Json -InputObject @([CameraInventory]::Enumerate()) -Compress
