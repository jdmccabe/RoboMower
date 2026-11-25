"""Local HTTPS identity for an explicitly selected PC address."""
from datetime import datetime, timedelta, timezone
import json
import os
import secrets
from tempfile import NamedTemporaryFile

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


def _certificate(subject,issuer,key,now,days):
    return (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=5))
            .not_valid_after(now+timedelta(days=days)))


def _issue(address,now,password):
    root_key=ec.generate_private_key(ec.SECP256R1())
    root_name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,f'RoboMower phone access {address}')])
    root=(
        _certificate(root_name,root_name,root_key,now,397)
        .add_extension(x509.BasicConstraints(ca=True,path_length=0),critical=True)
        .add_extension(x509.KeyUsage(digital_signature=False,content_commitment=False,key_encipherment=False,
            data_encipherment=False,key_agreement=False,key_cert_sign=True,crl_sign=True,
            encipher_only=None,decipher_only=None),critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(root_key.public_key()),critical=False)
        .sign(root_key,hashes.SHA256())
    )
    key=ec.generate_private_key(ec.SECP256R1())
    name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,str(address))])
    leaf=(
        _certificate(name,root_name,key,now,365)
        .add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True)
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(address)]),critical=False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(root_key.public_key()),critical=False)
        .sign(root_key,hashes.SHA256())
    )
    return {'root':root.public_bytes(serialization.Encoding.PEM).decode('ascii'),
            'certificate':leaf.public_bytes(serialization.Encoding.PEM).decode('ascii'),
            'key':key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                                    serialization.BestAvailableEncryption(password)).decode('ascii')}


def certificate_bundle(root,address,protect):
    now=datetime.now(timezone.utc)
    root.mkdir(parents=True,exist_ok=True)
    path=root/f'certificate-{address}.json'
    document=None
    if path.exists():
        try:
            document=json.loads(path.read_text(encoding='utf-8'))
            leaf=x509.load_pem_x509_certificate(document['certificate'].encode('ascii'))
            trusted=x509.load_pem_x509_certificate(document['root'].encode('ascii'))
            leaf.verify_directly_issued_by(trusted)
            names=leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            if names.get_values_for_type(x509.IPAddress)!=[address]:
                raise ValueError('Certificate address does not match.')
            if min(leaf.not_valid_after_utc,trusted.not_valid_after_utc)<=now:
                document=None
        except (KeyError,TypeError,OSError,ValueError,x509.ExtensionNotFound) as error:
            raise ValueError('The saved phone certificate could not be verified.') from error
    if document is None:
        password=secrets.token_urlsafe(32).encode('ascii')
        document=_issue(address,now,password)
        document['password']=protect(password).hex()
        with NamedTemporaryFile(mode='w',encoding='utf-8',dir=root,delete=False) as out:
            pending=out.name
            json.dump(document,out)
        os.replace(pending,path)
    else:
        password=protect(bytes.fromhex(document['password']),decrypt=True)
    trusted=x509.load_pem_x509_certificate(document['root'].encode('ascii'))
    leaf=x509.load_pem_x509_certificate(document['certificate'].encode('ascii'))
    return {'chain':document['certificate']+document['root'],'key':document['key'],'password':password.decode('ascii'),
            'public_ca':trusted.public_bytes(serialization.Encoding.DER),
            'ca_sha256':trusted.fingerprint(hashes.SHA256()).hex(),'expires_at':leaf.not_valid_after_utc.isoformat()}
