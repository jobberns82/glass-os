"""Wachtwoordcontrole via libpam met ctypes (standaardbibliotheek)."""
import ctypes
import ctypes.util
from ctypes import CFUNCTYPE, POINTER, Structure, byref, c_char_p, c_int, c_size_t, c_void_p

PAM_SUCCESS, PAM_PROMPT_ECHO_OFF = 0, 1


class Message(Structure):
    _fields_ = [("style", c_int), ("text", c_char_p)]


class Response(Structure):
    _fields_ = [("text", c_void_p), ("code", c_int)]


Conversation = CFUNCTYPE(c_int, c_int, POINTER(POINTER(Message)), POINTER(POINTER(Response)), c_void_p)


class Conv(Structure):
    _fields_ = [("call", Conversation), ("data", c_void_p)]


def check(user, password, service="glassos"):
    pam = ctypes.CDLL(ctypes.util.find_library("pam") or "libpam.so.0")
    libc = ctypes.CDLL(None)
    libc.calloc.restype = c_void_p
    libc.calloc.argtypes = [c_size_t, c_size_t]
    libc.strdup.restype = c_void_p
    libc.strdup.argtypes = [c_char_p]

    def talk(count, messages, responses, _data):
        memory = libc.calloc(count, ctypes.sizeof(Response))
        responses[0] = ctypes.cast(memory, POINTER(Response))
        for i in range(count):
            if messages[i].contents.style == PAM_PROMPT_ECHO_OFF:
                responses[0][i].text = libc.strdup(password.encode())
        return PAM_SUCCESS

    handle = c_void_p()
    conv = Conv(Conversation(talk), None)
    pam.pam_start.argtypes = [c_char_p, c_char_p, POINTER(Conv), POINTER(c_void_p)]
    for function in (pam.pam_authenticate, pam.pam_acct_mgmt, pam.pam_end):
        function.argtypes = [c_void_p, c_int]
    if pam.pam_start(service.encode(), user.encode(), byref(conv), byref(handle)) != PAM_SUCCESS:
        return False
    code = pam.pam_authenticate(handle, 0)
    if code == PAM_SUCCESS:
        code = pam.pam_acct_mgmt(handle, 0)
    pam.pam_end(handle, code)
    return code == PAM_SUCCESS
