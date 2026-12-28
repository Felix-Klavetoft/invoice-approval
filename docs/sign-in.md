# Who can call the core service

The core service checks every caller itself. Only the health check, `GET /healthz`, answers without a caller. Its answer names the mode the service is in.

## The two kinds of callers

| Caller | What it sends | What it can do | Name in the history |
| --- | --- | --- | --- |
| A program that hands in e-mails | The delivery key, in the header `X-Delivery-Key` | `POST /emails` and nothing else | `delivery key` |
| A person | A token, in the header `Authorization: Bearer <token>` | What the rights in the token allow | `user` and the id of the person |

A request with both headers is refused.

## The rights of a person

| Right | What it opens |
| --- | --- |
| `Invoices.Read` | `GET /invoices`, `GET /invoices/status`, `GET /invoices/waiting`, `GET /invoices/<id>`, `GET /invoices/<id>/file` and `GET /invoices/<id>/pages/<number>` for the invoices that the person is responsible for |
| `Invoices.ReadAll` | The same six for every invoice, and `GET /attachments/not-accepted` |
| `Invoices.Approve` | `POST /invoices/<id>/corrections`, `/approvals` and `/rejections`, for the invoices that the person may read. Without one of the two rights above it opens nothing |
| `Orders.Load` | `POST /suppliers` and `POST /purchase-orders`, in local mode |

No right lets a person hand in an e-mail.

The column `responsible` of an invoice holds the id of the person who is responsible for it. The service compares it with the id in the token. The [matching](matching.md) copies the id from the order. An invoice that has no responsible person is seen only with `Invoices.ReadAll`. That is so until it is matched, when no order was found then, and when its order has no such person. After a correction that names the order of another person, the invoice belongs to that person. While it waits, it also [follows its order](matching.md#the-responsible-person) to another person. After one that leaves the invoice without a saved order, it still belongs to the person it had, who can still see it.

A person with `Invoices.Approve` learns and decides more through [a correction](approval.md#what-a-correction-can-change-and-show) than the table says:

- The limits for approval count on the corrected total, so a correction can make one person enough where two were needed.
- They see the number and the saved bank account of a supplier that they write in a correction. When several saved suppliers have that name, they see those of the supplier of the saved order instead, also when that supplier has another name. Without a saved order they then see none.
- A correction can show that a number is already used on an invoice that they may not see.

## The answers

| Status | When |
| --- | --- |
| 401 | There is no token or key, or it is not valid. The answer is the same whatever is wrong. When the request has one `Authorization: Bearer` header and no delivery key, the log names the kind of fault |
| 403 | The caller is valid and does not have the right |
| 404 | The invoice does not exist, or the person may not see it. The two answers are the same. A search and a list leave the invoice out instead |
| 413 | The body is larger than 50 MB. A request that says so in its headers gets this answer before the caller is checked |
| 503 | The service cannot read the keys that it checks a token with, the database does not answer, or another request has locked the same records for more than 5 seconds |

The service checks the caller before it reads the body of a request.

Every successful answer, apart from the health check, has `Cache-Control: no-store`. It tells browsers and proxies to keep no copy.

## What is checked in a token

[PyJWT](https://github.com/jpadilla/pyjwt) checks the signature and the times. The service gives it the values to compare with. A token is valid when all of this holds:

- It is signed with RS256 by a key of the issuer. No other algorithm is accepted.
- `iss` is the issuer and `aud` is the core service, and nothing else.
- `exp` has not passed, and `nbf` and `iat` have. The clocks may differ by 60 seconds.
- `tid` is the tenant, and `oid` is the id of a person.

The rights come from `roles`. They count only when `scp` holds `access_as_user`, which says that an app calls for a person who is signed in. A token that an app gets for itself, or one that is meant for the app's own sign-in, has no `scp` and therefore no rights.

## The two modes

`CORE_MODE` is `local` or `live`. The service does not start with any other value or without one, and not when a setting that the table names for the mode is missing. It does not check the settings of the database when it starts.

| | Local | Live |
| --- | --- | --- |
| Who signs the tokens | A test issuer on your computer | Microsoft Entra ID |
| Settings | `TEST_ISSUER_PUBLIC_KEY_FILE`, `DELIVERY_KEY` | `ENTRA_TENANT_ID`, `ENTRA_APP_ID`, `DELIVERY_KEY` |
| Routes | All | All but `POST /suppliers` and `POST /purchase-orders` |

`DELIVERY_KEY` has at least 32 characters. Each is a letter, a digit, a sign or a space in ASCII.

### Local mode

The program `invoice_approval.local_issuer` signs a token for one of two test users. It is valid for an hour.

| Test user | Rights |
| --- | --- |
| `vera` | `Invoices.ReadAll`, `Invoices.Approve`, `Orders.Load` |
| `omar` | `Invoices.Read`, `Invoices.Approve` |

[The approval page](approval-page.md) signs in the same two users, without a password.

Anyone who can read the test issuer's private key can sign in as anyone in local mode. The core service itself reads only the public key.

Local mode is meant for one computer, but the service does not check that. Without `--host`, `uvicorn` listens on 127.0.0.1. With another address in `--host`, the service starts in local mode there too. A caller still needs the delivery key or a token signed with the test issuer's key.

### Keys on the command line

Other users of the same computer can see the arguments of a running program. A `curl` command with `--header "X-Delivery-Key: ..."` therefore shows them the delivery key while it runs. `curl` hides the token in `--oauth2-bearer` just after it starts, but not one in `--header "Authorization: ..."`. Use such commands only with the keys of local mode, on a computer that you do not share.

### Live mode

Live mode has not been tried against Microsoft Entra ID. The tests give it keys and tokens in the documented format, from a stand-in on the same computer.

The service loads neither the test issuer nor the test users. It reads the public keys from `https://login.microsoftonline.com/<tenant>/discovery/v2.0/keys`. It keeps them for five minutes. When a token names a key that it does not have, it reads them again, but not within 30 seconds of the last time it got them.

It is a fault when the address does not answer, when the service cannot read the answer, and when the answer has no RSA key for signatures with an id and at least 2048 bits. After a fault, the service keeps the keys it has saved and does not ask again for five seconds. A token that names a saved key is still checked with it, for the rest of the five minutes, and does not wait while another request reads the keys. A token that names another key gets 503 until the keys have been read.

It expects this from the app registration of the core service:

- `ENTRA_TENANT_ID` is the id of the tenant, and `ENTRA_APP_ID` is the client id of the registration.
- `requestedAccessTokenVersion` is 2. Microsoft's older tokens have another issuer and are refused.
- It exposes the scope `access_as_user`.
- It has the app roles `Invoices.Read`, `Invoices.ReadAll` and `Invoices.Approve`, given to users.
